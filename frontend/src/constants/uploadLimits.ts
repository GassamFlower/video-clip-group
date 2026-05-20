/** 与后端 `files.py` 中素材上传上限保持一致（产品：单文件 800MB、单次请求最多 20 文件） */
export const MAX_ASSET_UPLOAD_BYTES = 800 * 1024 * 1024
export const MAX_ASSET_MULTI_FILES = 20
