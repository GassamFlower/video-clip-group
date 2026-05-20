<template>
  <div class="guide">
    <el-alert type="info" show-icon :closable="false" class="guide-top">
      <template #title>写给剪辑同事</template>
      <p class="guide-top-p">
        本页和「任务」页一起用：<strong>任务页</strong>负责选视频、改参数、识别与合成；<strong>设置页</strong>负责个人默认习惯、预设库、环境自检与成片编码偏好。不必懂编程。若界面是浏览器打开的本地服务，请保持该标签页在合成过程中不要关，以免看不到实时日志（后台任务一般会跑完，以实际版本为准）。
      </p>
    </el-alert>

    <el-collapse v-model="open" class="guide-collapse">
      <el-collapse-item title="① 第一次使用：素材放哪？还能怎么传？" name="1">
        <ul class="guide-list">
          <li>
            <strong>方式 A（传统）</strong>：把文件放进项目目录——<strong>视频</strong> →
            <code>inputs/videos</code>；<strong>贴片</strong>（角标、水印）→ <code>inputs/stickers</code>；<strong>人工字幕</strong>（可选）→
            <code>inputs/subtitles</code>，且 <code>.srt</code> 主文件名与视频主名一致（例：<code>我的作品.mp4</code> 配
            <code>我的作品.srt</code>）。
          </li>
          <li>
            <strong>方式 B（推荐）</strong>：在任务页点 <strong>「素材管理」</strong>，在抽屉里<strong>拖拽或点击上传</strong>视频 / 贴片 / 字幕；可预览、删除；在本机用
            <code>localhost</code> 打开页面时可<strong>打开所在文件夹</strong>，若用<strong>服务器 IP / 域名</strong>访问则会<strong>复制目录或文件的相对路径</strong>到剪贴板，便于在服务器上粘贴进资源管理器。成片在
            <code>outputs</code>，同一入口里也能查看与下载。
          </li>
          <li><strong>成片</strong>默认输出到 <code>outputs</code>；任务表里「输出成片」列写的是文件名。</li>
        </ul>
      </el-collapse-item>

      <el-collapse-item title="② 任务页：日常怎么点？（导入 → 编辑 → 识别 / 渲染）" name="2">
        <ol class="guide-list ordered">
          <li>
            <strong>导入任务行</strong>：点 <strong>「扫描并导入视频」</strong>，会把 <code>inputs/videos</code> 里尚未出现在任务表的视频各加成一行；若刚用「素材管理」上传，可先刷新再扫描。
          </li>
          <li>
            <strong>组合生成（多视频 × 多贴片）</strong>：点 <strong>「组合生成（视频×贴片）」</strong>，勾选要参与的视频与贴片，设置输出文件名模板、贴片角点与缩放、是否带字幕等，一键生成多行任务（适合同一批视频要套不同角标）。
          </li>
          <li>
            <strong>改单条参数</strong>：点该行的 <strong>「编辑」</strong>，左侧改字幕模式、识别模型、字体颜色、贴片图层等；右侧为 <strong>9:16 竖屏预览</strong>，贴片可按住拖动，坐标会写回表单。
          </li>
          <li>
            <strong>「字幕」</strong>：打开简易编辑器改对应视频的 <code>.srt</code>（适合已有文稿微调时间轴或错别字）。
          </li>
          <li>
            <strong>「ASR」</strong>：仅语音识别生成字幕文件，不合成视频；适合先出字再人工改。
          </li>
          <li>
            <strong>「渲染」</strong>：按当前行参数合成带字幕与贴片的成片。
          </li>
          <li>
            <strong>批量</strong>：左侧勾选多行后点 <strong>「批量 ASR」</strong> 或 <strong>「批量渲染」</strong>。点「批量渲染」会弹出小面板：可设<strong>并发数</strong>（机器卡时可调小）、可选<strong>渲染成功后把源视频归档</strong>到
            <code>inputs/videos/done</code>（仅当该视频在本批次里<strong>全部成功</strong>才移动）。右侧<strong>进度 / 日志</strong>会显示整体与单条状态。
          </li>
          <li>
            <strong>列表勾选与刷新</strong>：勾选多行后，顶部会出现「已选 N 行」提示，此时列表<strong>自动慢刷新</strong>，避免勾选被刷掉；批量操作提交后会清空勾选。需要立刻同步任务表时点 <strong>「刷新列表」</strong>。
          </li>
        </ol>
      </el-collapse-item>

      <el-collapse-item title="③ 任务表上的「状态」与成片操作" name="3">
        <ul class="guide-list">
          <li>
            合成或识别进行时，<strong>「状态」</strong>列会显示排队 / 识别中 / 渲染中等；部分阶段会带细进度条。完成后显示<strong>已完成</strong>。
          </li>
          <li>
            当某行已完成后，操作列会出现 <strong>「预览」</strong>：在浏览器里直接播放 <code>outputs</code> 里对应文件。<strong>「打开」</strong>在本机用
            <code>localhost</code> 访问且服务跑在带桌面的会话中时，会在<strong>运行服务的那台电脑</strong>上打开资源管理器；若用<strong>局域网 IP / 域名</strong>访问本页，则按钮显示为<strong>「复制路径」</strong>，将成片相对路径复制到剪贴板，请在服务器桌面粘贴使用。
          </li>
          <li>
            若状态为<strong>失败</strong>，可把鼠标移到红色短说明上查看完整报错关键词，并把右侧<strong>日志</strong>里对应段落截屏给技术支持。
          </li>
        </ul>
      </el-collapse-item>

      <el-collapse-item title="④ 本页（设置）四个标签分别干什么？" name="4">
        <dl class="guide-dl">
          <dt>使用说明</dt>
          <dd>就是当前这份图文，可随时展开复习。</dd>
          <dt>新建任务默认值</dt>
          <dd>
            影响<strong>以后新加的任务</strong>（含「扫描并导入」「组合生成」生成的新行）的初始参数，例如默认字体、字幕位置、识别模型等；<strong>不会自动覆盖已存在的老任务</strong>。
          </dd>
          <dt>预设管理</dt>
          <dd>
            把一套参数起名保存；在任务页可对<strong>勾选的若干行</strong>套用预设，或在本标签里<strong>套用到全部任务</strong>（会改整张表，务必确认后再点）。在任务页<strong>编辑某条任务</strong>时，也可点抽屉底部的
            <strong>「另存为预设」</strong>，把当前调好的字幕样式或贴片图层存成新预设。
          </dd>
          <dt>系统状态</dt>
          <dd>
            查看 FFmpeg 路径与版本摘要、磁盘空间、Python 版本、CPU 核数与建议并发等。下方 <strong>「成片编码偏好」</strong>可写回
            <code>config/settings.ini</code>：<strong>自动</strong>表示在 FFmpeg 支持时优先硬件编码（如 NVENC），否则用
            <code>libx264</code>；<strong>尽量用硬件 / 只用 CPU</strong> 可按机器情况选择；可选「强制编码器」覆盖自动选择（须当前 FFmpeg 真的支持该编码器名）。**成片 NVENC 与语音识别 ASR 不是同一套栈**：成片看本页
            <strong>硬件编码器列表</strong>；ASR 使用 <strong>faster-whisper（ctranslate2）</strong>，以「ASR（faster-whisper / ctranslate2）」一行为准，与「PyTorch CUDA」是否可用无关。
          </dd>
          <dt>ASR 术语纠错</dt>
          <dd>
            在 <strong>设置 → ASR 术语纠错</strong> 维护「识别常见错法 → 正确写法」（健康/医药等同音词尤其适合），保存到当前工作区
            <code>config/asr_lexicon.json</code>；识别时先于口播纠偏生效。与任务里「口播文案（纠偏）」配合：词典纠字、口播纠句。
          </dd>
        </dl>
      </el-collapse-item>

      <el-collapse-item title="⑤ 常见疑问与排错提示" name="5">
        <ul class="guide-list">
          <li><strong>为什么识别很慢？</strong>模型越大越慢；首次还会下载模型。可先选较小模型跑通流程。</li>
          <li><strong>为什么没出字幕？</strong>看该行「字幕模式」：选「仅人工」则必须在 <code>inputs/subtitles</code> 放好同名 <code>.srt</code>；选「无字幕」则整条不会烧录字幕。</li>
          <li><strong>合成报错 FFmpeg / 编码器？</strong>到「系统状态」看 FFmpeg 路径；编码失败可尝试把成片编码改为 <strong>只用 CPU</strong> 或清空「强制编码器」再保存。</li>
          <li><strong>中文变方块？</strong>在任务或默认值里把字体改成系统已装的中文字体（如微软雅黑、黑体）。</li>
          <li>
            <strong>「打开」文件夹没反应？</strong>若在本机访问：多为服务未在带桌面的 Windows 会话运行、或路径权限限制；可直接进项目下的
            <code>outputs</code>。若从<strong>其它电脑</strong>用浏览器访问：请用<strong>预览 / 下载</strong>或<strong>复制路径</strong>，不要期望在您的电脑上弹出服务端磁盘目录。
          </li>
        </ul>
      </el-collapse-item>
    </el-collapse>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

/** 默认展开前几节，减少首次阅读成本 */
const open = ref(['1', '2', '3'])
</script>

<style scoped>
.guide {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.guide-top :deep(.el-alert__title) {
  font-size: 15px;
  font-weight: 700;
}
.guide-top-p {
  margin: 8px 0 0;
  font-size: 14px;
  line-height: 1.65;
  color: var(--el-text-color-regular);
}
.guide-collapse {
  border: none;
}
.guide-collapse :deep(.el-collapse-item) {
  margin-bottom: 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  overflow: hidden;
  background: #fff;
}
.guide-collapse :deep(.el-collapse-item__header) {
  font-weight: 600;
  padding: 0 16px;
  height: 48px;
  background: linear-gradient(180deg, #fafbfc 0%, #f4f6f8 100%);
}
.guide-collapse :deep(.el-collapse-item__content) {
  padding: 12px 16px 16px;
  font-size: 14px;
  line-height: 1.65;
  color: var(--el-text-color-regular);
}
.guide-list {
  margin: 0;
  padding-left: 1.2em;
}
.guide-list.ordered {
  padding-left: 1.4em;
}
.guide-list li {
  margin-bottom: 8px;
}
.guide-list.ordered li {
  margin-bottom: 8px;
}
.guide-list code {
  font-size: 12px;
  padding: 1px 6px;
  background: #f1f5f9;
  border-radius: 4px;
  color: #0f172a;
}
.guide-dl {
  margin: 0;
}
.guide-dl dt {
  font-weight: 600;
  color: var(--el-text-color-primary);
  margin-top: 10px;
}
.guide-dl dt:first-child {
  margin-top: 0;
}
.guide-dl dd {
  margin: 4px 0 0 0;
  padding-left: 0;
  color: var(--el-text-color-regular);
}
</style>
