# Mihari Voice API

基于 FastAPI 和 MLX 框架构建的语音生成服务，专为 Apple Silicon 优化。

## 功能

- 支持多种语音后端（目前支持 MLX）。
- 基于角色（Role）的语音生成。
- 简单的 API Key 身份验证。
- 实时生成进度显示。

## 快速开始

### 安装依赖

确保已安装 `uv`，然后运行：

```bash
uv sync
```

### 配置文件

复制示例配置并修改（`config.json` 已在 `.gitignore` 中，不会被提交）：

```bash
cp example.config.json config.json
```

`config.json` 格式如下：

```json
{
  "api_keys": [
    "your_api_key_here"
  ],
  "provider": "mlx",
  "model_id": "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16",
  "voicedef_url": "https://github.com/mihari-bot/voicedef",
  "voicedef_local_path": "data/voicedef/local"
}
```

- `voicedef_url`: 远程角色定义仓库。每次启动时，程序会自动拉取并强制覆盖本地缓存。
- `voicedef_local_path`: 本地角色定义目录。用于开发调试或存放私有角色。

### 角色定义目录格式

无论是远程仓库还是本地目录，其结构必须遵循以下标准：

```text
voicedef/
├── *.json          # 角色配置文件（支持多个，例如 roles.json, custom.json）
└── refs/           # 语音参考文件目录
    └── your_audio.wav
```

每个 `.json` 文件的格式如下：

```json
{
  "角色名称": {
    "ref_audio": "refs/your_audio.wav",
    "ref_text": "参考音频对应的文字内容",
    "lang_code": "zh"
  }
}
```

> 注意：`ref_audio` 的路径是相对于该 `roles.json` 文件所在目录的相对路径。

### 启动服务

使用 `uv` 启动：

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## API 使用

所有接口均需在 Header 中包含身份验证信息：
`Authorization: <your_api_key>` 或 `Authorization: Bearer <your_api_key>`

### 1. 查询角色列表

**GET** `/roles`

返回示例：
```json
["谷恒条野"]
```

### 2. 生成语音

**POST** `/generate`

请求体：
```json
{
  "text": "其实我谂咗好耐，真系好钟意你，你知唔知呀？",
  "role": "谷恒条野"
}
```

返回：`audio/wav` 二进制流。

## 开发

测试音频文件存放在 `refs/` 目录下。
可以通过修改 `config.json` 中的 `model_id` 来更换 MLX 模型。
