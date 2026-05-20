"""后台线程调用 task_core，经 WebSocket 推送日志与进度。"""
from __future__ import annotations

import multiprocessing
import os
import re
import shutil
import threading
from collections import defaultdict
from queue import Empty
from typing import Any, Callable, Dict, List, Optional, Tuple

import task_core
from app.services.task_mp_worker import run_asr_in_subprocess, run_render_in_subprocess
from app.services.task_runtime_state import TaskRuntimeStore
from app.services.ws_manager import WSManager


def _parse_progress_from_log(msg: str) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", msg)
    if m:
        try:
            return min(100.0, max(0.0, float(m.group(1))))
        except ValueError:
            return None
    return None


class TaskRunner:
    def __init__(self, ws_manager: WSManager) -> None:
        self.ws = ws_manager
        self._lock = threading.Lock()
        # 单任务 ASR / 渲染：子进程，便于 terminate 中止（线程无法打断 C 扩展里的 Whisper）
        self._active_proc: dict[str, multiprocessing.Process] = {}
        self._cancel_requested: set[str] = set()
        # 批量 ASR / 顺序批量渲染：在「任务与任务之间」检查
        self._batch_abort = threading.Event()

    def active_job_count(self) -> int:
        """当前存活的 ASR/渲染子进程数（运维指标用）。"""
        with self._lock:
            return sum(1 for p in self._active_proc.values() if p.is_alive())

    def request_batch_cancel(self) -> None:
        self._batch_abort.set()

    def cancel_task(self, task_id: str) -> bool:
        """终止该任务行正在跑的子进程（若有）。返回是否发起了终止。"""
        tid = str(task_id)
        with self._lock:
            proc = self._active_proc.get(tid)
        if proc is None or not proc.is_alive():
            return False
        with self._lock:
            self._cancel_requested.add(tid)
        try:
            proc.terminate()
        except Exception:
            pass
        try:
            proc.join(timeout=20)
        except Exception:
            pass
        return True

    def _emit_progress(
        self,
        task_id: str,
        status: str,
        progress: float,
        msg: str,
        runtime: TaskRuntimeStore,
        workspace: Optional[str],
    ) -> None:
        self.ws.task_progress(task_id, status, progress, msg, workspace=workspace)
        runtime.record_progress(task_id, status, progress, msg)

    def _log_factory(
        self, task_id: str, runtime: TaskRuntimeStore, workspace: Optional[str]
    ) -> Callable[[str], None]:
        def cb(msg: str) -> None:
            self.ws.log(task_id, msg, workspace=workspace)
            if task_id == "batch":
                # 批量渲染共用一个 log 通道，不能把子任务的「估算 %」写到 batch 伪任务上
                return
            p = _parse_progress_from_log(msg)
            if p is not None:
                st = "rendering" if "[渲染]" in msg else "asr"
                # 同一句已通过 ws.log 下发；task_progress 再带全文会在前端拼出「[n] asr x% 同句」重复
                if st == "rendering" and "[渲染]" in msg:
                    detail = ""
                elif st == "asr" and "[ASR]" in msg:
                    detail = ""
                else:
                    detail = msg
                self._emit_progress(task_id, st, p, detail, runtime, workspace)

        return cb

    def _supervise_subprocess(
        self,
        *,
        row_index: str,
        proc: multiprocessing.Process,
        q: Any,
        log: Callable[[str], None],
        runtime: TaskRuntimeStore,
        workspace: Optional[str],
        initial_status: str,
        initial_msg: str,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """从队列拉日志；子进程结束后返回 (result_dict, error_text)。"""
        was_cancel = False
        self._emit_progress(row_index, initial_status, 0, initial_msg, runtime, workspace)
        result: Optional[Dict[str, Any]] = None
        err: Optional[str] = None
        try:
            while True:
                try:
                    kind, payload = q.get(timeout=0.35)
                    if kind == "log":
                        log(str(payload))
                    elif kind == "done":
                        result = payload  # type: ignore[assignment]
                    elif kind == "err":
                        err = str(payload)
                except Empty:
                    if proc.exitcode is not None:
                        break
                    continue
            proc.join(timeout=5)
            while True:
                try:
                    kind, payload = q.get_nowait()
                    if kind == "log":
                        log(str(payload))
                    elif kind == "done":
                        result = payload  # type: ignore[assignment]
                    elif kind == "err":
                        err = str(payload)
                except Empty:
                    break
        finally:
            if proc.is_alive():
                try:
                    proc.terminate()
                except Exception:
                    pass
                try:
                    proc.join(timeout=8)
                except Exception:
                    pass
            with self._lock:
                was_cancel = str(row_index) in self._cancel_requested
                self._active_proc.pop(str(row_index), None)
                self._cancel_requested.discard(str(row_index))
        if was_cancel:
            return None, "用户已停止"
        if result is None and err is None and proc.exitcode not in (0, None):
            err = f"子进程异常退出 code={proc.exitcode}"
        return result, err

    def run_render_row(
        self,
        row_index: str,
        row: dict,
        *,
        data_root: str,
        runtime: TaskRuntimeStore,
        workspace: Optional[str] = None,
    ) -> None:
        def worker() -> None:
            log = self._log_factory(row_index, runtime, workspace)
            ctx = multiprocessing.get_context("spawn")
            q = ctx.Queue()
            proc = ctx.Process(
                target=run_render_in_subprocess,
                args=(row, data_root, q),
            )
            with self._lock:
                self._active_proc[str(row_index)] = proc
            proc.start()
            try:
                result, err = self._supervise_subprocess(
                    row_index=row_index,
                    proc=proc,
                    q=q,
                    log=log,
                    runtime=runtime,
                    workspace=workspace,
                    initial_status="rendering",
                    initial_msg="开始渲染（子进程）…",
                )
                if err:
                    self.ws.log(row_index, err, "error", workspace=workspace)
                    self._emit_progress(row_index, "failed", 0, err[:800], runtime, workspace)
                    return
                if result is None:
                    self._emit_progress(row_index, "failed", 0, "用户已停止", runtime, workspace)
                    return
                st = result.get("status", "")
                if st == "success":
                    self._emit_progress(
                        row_index, "completed", 100, result.get("output_path", ""), runtime, workspace
                    )
                elif st == "skip":
                    self._emit_progress(row_index, "skipped", 0, result.get("message", ""), runtime, workspace)
                else:
                    self._emit_progress(row_index, "failed", 0, result.get("message", ""), runtime, workspace)
            except Exception as exc:
                self.ws.log(row_index, str(exc), "error", workspace=workspace)
                self._emit_progress(row_index, "failed", 0, str(exc), runtime, workspace)

        threading.Thread(target=worker, daemon=True).start()

    def run_asr_row(
        self,
        row_index: str,
        row: dict,
        *,
        data_root: str,
        runtime: TaskRuntimeStore,
        workspace: Optional[str] = None,
    ) -> None:
        def worker() -> None:
            log = self._log_factory(row_index, runtime, workspace)
            ctx = multiprocessing.get_context("spawn")
            q = ctx.Queue()
            proc = ctx.Process(
                target=run_asr_in_subprocess,
                args=(row, data_root, q),
            )
            with self._lock:
                self._active_proc[str(row_index)] = proc
            proc.start()
            try:
                result, err = self._supervise_subprocess(
                    row_index=row_index,
                    proc=proc,
                    q=q,
                    log=log,
                    runtime=runtime,
                    workspace=workspace,
                    initial_status="asr",
                    initial_msg="开始 ASR（子进程，可点「停止」中断）…",
                )
                if err:
                    self.ws.log(row_index, err, "error", workspace=workspace)
                    self._emit_progress(row_index, "failed", 0, err[:800], runtime, workspace)
                    return
                if result is None:
                    self._emit_progress(row_index, "failed", 0, "用户已停止", runtime, workspace)
                    return
                st = result.get("status", "")
                if st == "success":
                    self._emit_progress(
                        row_index, "completed", 100, result.get("srt_path", "") or "", runtime, workspace
                    )
                elif st == "skip":
                    self._emit_progress(row_index, "skipped", 0, result.get("message", ""), runtime, workspace)
                else:
                    self._emit_progress(row_index, "failed", 0, result.get("message", ""), runtime, workspace)
            except Exception as exc:
                self.ws.log(row_index, str(exc), "error", workspace=workspace)
                self._emit_progress(row_index, "failed", 0, str(exc), runtime, workspace)

        threading.Thread(target=worker, daemon=True).start()

    def _archive_videos(
        self,
        data_root: str,
        rows: List[tuple[str, dict]],
        per_video_results: dict[str, list[bool]],
        log: Callable[[str], None],
    ) -> int:
        """全部命中任务都成功的视频，移动到 inputs/videos/done/。返回归档数量。"""
        done_dir = os.path.join(data_root, "inputs", "videos", "done")
        os.makedirs(done_dir, exist_ok=True)
        moved = 0
        for video_name, statuses in per_video_results.items():
            if not video_name or not statuses or not all(statuses):
                continue
            src = os.path.join(data_root, "inputs", "videos", video_name)
            if not os.path.isfile(src):
                continue
            dst = os.path.join(done_dir, video_name)
            base, ext = os.path.splitext(video_name)
            i = 1
            while os.path.exists(dst):
                dst = os.path.join(done_dir, f"{base}_{i}{ext}")
                i += 1
            try:
                shutil.move(src, dst)
                moved += 1
                log(f"  [归档] {video_name} → inputs/videos/done/{os.path.basename(dst)}")
            except Exception as exc:
                log(f"  [警告] 归档失败 {video_name}: {exc}")
        return moved

    def run_batch_render(
        self,
        rows: List[tuple[str, dict]],
        *,
        data_root: str,
        runtime: TaskRuntimeStore,
        max_workers: int = 1,
        archive_videos: bool = False,
        workspace: Optional[str] = None,
    ) -> None:
        def worker() -> None:
            total = len(rows)
            done = 0
            failed = 0
            log_all = self._log_factory("batch", runtime, workspace)
            self._batch_abort.clear()

            def log(msg: str) -> None:
                log_all(msg)

            per_video: dict[str, list[bool]] = defaultdict(list)

            try:
                for tid, _row in rows:
                    self._emit_progress(tid, "queued", 0, "已加入队列", runtime, workspace)

                task_list = [r[1] for r in rows]
                if max_workers <= 1:
                    for idx, (tid, row) in enumerate(rows):
                        if self._batch_abort.is_set():
                            log("  [批量] 用户已中止，后续任务不再渲染")
                            for j in range(idx, len(rows)):
                                t2 = rows[j][0]
                                self._emit_progress(t2, "skipped", 0, "批量已中止", runtime, workspace)
                            break
                        name = task_core._get(row, "视频文件名") or tid
                        self._emit_progress(tid, "rendering", 0, "开始渲染…", runtime, workspace)
                        self.ws.batch_progress(total, done, failed, name, workspace=workspace)
                        ok = False
                        try:
                            res = task_core.run_single_task(row, base_dir=data_root, log=log)
                            if res.get("status") == "success":
                                done += 1
                                ok = True
                                self._emit_progress(
                                    tid, "completed", 100, res.get("output_path", ""), runtime, workspace
                                )
                            elif res.get("status") == "skip":
                                self._emit_progress(tid, "skipped", 0, res.get("message", ""), runtime, workspace)
                                self.ws.log(tid, res.get("message", "skip"), "warning", workspace=workspace)
                            else:
                                failed += 1
                                self._emit_progress(tid, "failed", 0, res.get("message", ""), runtime, workspace)
                        except Exception as exc:
                            failed += 1
                            self._emit_progress(tid, "failed", 0, str(exc), runtime, workspace)
                        per_video[name].append(ok)
                        self.ws.batch_progress(total, done, failed, name, workspace=workspace)
                else:
                    if self._batch_abort.is_set():
                        log("  [批量] 已在开始前中止")
                    else:
                        results = task_core.run_batch_tasks(
                            task_list, max_workers=max_workers, log=log, base_dir=data_root
                        )
                        for i, res in enumerate(results):
                            tid = rows[i][0]
                            name = task_core._get(rows[i][1], "视频文件名") or tid
                            ok = isinstance(res, dict) and res.get("status") == "success"
                            if ok:
                                done += 1
                                self._emit_progress(
                                    tid, "completed", 100, res.get("output_path", ""), runtime, workspace
                                )
                            elif isinstance(res, dict) and res.get("status") == "skip":
                                self._emit_progress(tid, "skipped", 0, res.get("message", ""), runtime, workspace)
                                self.ws.log(tid, res.get("message", "skip"), "warning", workspace=workspace)
                            else:
                                failed += 1
                                msg = res.get("message", "") if isinstance(res, dict) else str(res)
                                self._emit_progress(tid, "failed", 0, msg, runtime, workspace)
                            per_video[name].append(ok)
                        self.ws.batch_progress(total, done, failed, "", workspace=workspace)
            finally:
                self.ws.batch_progress(total, done, failed, "", workspace=workspace)
                self.ws.log("batch", f"批量渲染结束: 成功 {done}, 失败 {failed}", workspace=workspace)
                if archive_videos:
                    moved = self._archive_videos(data_root, rows, per_video, log)
                    if moved:
                        self.ws.log("batch", f"已归档 {moved} 个源视频到 inputs/videos/done/", workspace=workspace)
                    else:
                        self.ws.log(
                            "batch",
                            "本批次无可归档视频（任务未全部成功或源视频已不存在）",
                            workspace=workspace,
                        )

        threading.Thread(target=worker, daemon=True).start()

    def run_batch_asr(
        self,
        rows: List[tuple[str, dict]],
        *,
        data_root: str,
        runtime: TaskRuntimeStore,
        workspace: Optional[str] = None,
    ) -> None:
        """
        批量 ASR：与单条 ASR 一致，每条在独立子进程中执行 run_asr_only。
        历史上曾在主线程内直接调 Whisper，且日志走 batch 通道导致不解析「[ASR] 进度」，
        界面长期停在估算 ~60%，也无法对单条点「停止」terminate 子进程。
        """

        def worker() -> None:
            total = len(rows)
            done = 0
            failed = 0
            log_batch = self._log_factory("batch", runtime, workspace)
            self._batch_abort.clear()

            def progress_cb(i: int, label: str) -> None:
                row = rows[i][1] if i < len(rows) else {}
                name = task_core._get(row, "视频文件名") or str(i)
                self.ws.batch_progress(total, done, failed, f"{name} ({label})", workspace=workspace)

            try:
                log_batch(f"  [批量] 共 {total} 条 ASR，顺序子进程执行（与行内「ASR」相同，总耗时约为各条相加）")
                for i, (tid, row) in enumerate(rows):
                    if self._batch_abort.is_set():
                        log_batch("  [批量] 用户已中止，剩余任务不再识别")
                        for j in range(i, len(rows)):
                            tj = rows[j][0]
                            self._emit_progress(tj, "skipped", 0, "批量已中止", runtime, workspace)
                        progress_cb(min(i, max(0, len(rows) - 1)), "已中止")
                        break

                    video_name = task_core._get(row, "视频文件名")
                    progress_cb(i, "识别中")
                    if not video_name:
                        self._emit_progress(tid, "skipped", 0, "视频文件名为空", runtime, workspace)
                        progress_cb(i, "跳过")
                        continue

                    forced = dict(row)
                    forced["强制重做ASR"] = "1"
                    log_row = self._log_factory(tid, runtime, workspace)
                    ctx = multiprocessing.get_context("spawn")
                    q = ctx.Queue()
                    proc = ctx.Process(
                        target=run_asr_in_subprocess,
                        args=(forced, data_root, q),
                    )
                    with self._lock:
                        self._active_proc[str(tid)] = proc
                    proc.start()
                    try:
                        result, err = self._supervise_subprocess(
                            row_index=tid,
                            proc=proc,
                            q=q,
                            log=log_row,
                            runtime=runtime,
                            workspace=workspace,
                            initial_status="asr",
                            initial_msg="开始 ASR（子进程，批量队列）…",
                        )
                    except Exception as exc:
                        failed += 1
                        log_batch(f"  [错误] {video_name} ASR 异常: {exc}")
                        self._emit_progress(tid, "failed", 0, str(exc)[:800], runtime, workspace)
                        progress_cb(i, "失败")
                        continue

                    if err:
                        failed += 1
                        self.ws.log(tid, err, "error", workspace=workspace)
                        self._emit_progress(tid, "failed", 0, err[:800], runtime, workspace)
                        progress_cb(i, "失败")
                    elif result is None:
                        failed += 1
                        self._emit_progress(tid, "failed", 0, "用户已停止", runtime, workspace)
                        progress_cb(i, "已停止")
                    else:
                        st = result.get("status", "")
                        if st == "success":
                            done += 1
                            self._emit_progress(
                                tid, "completed", 100, result.get("srt_path", "") or "", runtime, workspace
                            )
                            progress_cb(i, "已识别")
                        elif st == "skip":
                            self.ws.log(tid, result.get("message", "skip"), "warning", workspace=workspace)
                            self._emit_progress(tid, "skipped", 0, result.get("message", ""), runtime, workspace)
                            progress_cb(i, "跳过")
                        else:
                            failed += 1
                            self._emit_progress(tid, "failed", 0, result.get("message", ""), runtime, workspace)
                            progress_cb(i, "失败")
            except Exception as exc:
                self.ws.log("batch", str(exc), "error", workspace=workspace)
            self.ws.batch_progress(total, done, failed, "", workspace=workspace)
            self.ws.log("batch", f"批量 ASR 结束: 成功 {done}, 失败 {failed}", workspace=workspace)

        threading.Thread(target=worker, daemon=True).start()
