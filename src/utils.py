import os
import shutil
import configparser


def ensure_dir(dir_path):
    """创建目录（若不存在）。"""
    os.makedirs(dir_path, exist_ok=True)


def setup_project_dirs(base_path):
    """初始化项目所需的数据目录。"""
    dirs = [
        os.path.join(base_path, 'inputs', 'videos'),
        os.path.join(base_path, 'inputs', 'stickers'),
        os.path.join(base_path, 'inputs', 'subtitles'),
        os.path.join(base_path, 'outputs'),
        os.path.join(base_path, 'temp'),
        os.path.join(base_path, 'config'),
    ]
    for d in dirs:
        ensure_dir(d)
    print("[初始化] 项目目录结构已就绪。")


def clean_temp(base_path):
    """清空临时文件夹。"""
    temp_dir = os.path.join(base_path, 'temp')
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir)
        os.makedirs(temp_dir)
        print("[清理] 临时文件已清空。")


def load_settings(base_path):
    """
    读取 config/settings.ini，返回 configparser.ConfigParser 对象。
    若文件不存在则返回带默认值的对象。
    """
    cfg = configparser.ConfigParser()
    ini_path = os.path.join(base_path, 'config', 'settings.ini')
    if os.path.exists(ini_path):
        cfg.read(ini_path, encoding='utf-8')
    return cfg
