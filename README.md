# 理论入专业｜AI 辅助专业场景案例生成与互动学习平台

本项目将首页、互动游戏和 FastAPI 后端合并部署，整体采用统一的高校思政课红金暖白学术视觉风格。

## 项目文件

- `index.html`：平台首页，负责统一教学配置、院系与具体专业选择、AI 思政案例教案生成（支持纯文本无符号复制、带格式教案复制、导出 Word `.doc` 与 TXT），并将配置无刷新同步至游戏模块。
- `game.html`：互动思辨课堂页面，包含教师备课、离线二维码、学生扫码闯关、原理沙盘、成绩报告和教师实时学情看板；院系与具体专业从首页自动带入，不再重复选择。
- `knowledge.js`：2023 年版《马克思主义基本原理》知识清单（288 条），由首页与互动课堂共用。
- `main.py`：FastAPI 后端，提供页面路由、SSE 流式 AI 案例生成、IP 滑动窗口限流、以及基于 SQLite WAL + Supabase 补偿同步的课堂成绩接口。
- `requirements.txt`：Python 依赖。
- `render.yaml`：Render 部署配置。

## 本地运行

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

浏览器打开 `http://127.0.0.1:8000`。

## 环境变量

AI 案例生成功能需要在部署平台配置：

- `LLM_API_KEY`：模型服务 API Key。
- `LLM_BASE_URL`：模型服务接口地址；默认 `https://api.siliconflow.cn/v1`。
- `LLM_MODEL`：模型名称；默认 `deepseek-ai/DeepSeek-V4.1-Flash`。
- `RATE_LIMIT_PER_MIN` / `RATE_LIMIT_PER_DAY`（可选）：单个 IP 的生成限流次数，默认每分钟 5 次、每天 50 次。

成绩云端同步可选配置：

- `SUPABASE_URL`：Supabase 项目 URL。
- `SUPABASE_SERVICE_ROLE_KEY`：Supabase Secret Key（不要写入前端或提交到 GitHub）。
- `GAME_RESULTS_DB`（可选）：持久磁盘上的 SQLite 路径。

## 本次优化亮点

1. **统一思政课视觉风格**：首页与互动课堂（含嵌入式、全屏端、学生扫码端、沙盘画布与教师大屏）全面统一为“思政红 + 典雅金 + 宣纸暖白”学术风，视觉庄重大气、前后一致。
2. **生成的案例教师可直接复制可用**：
   - 后端提示词去除 AI 寒暄语，严格输出七大标准思政教案板块并融入价值引领；
   - 前端提供**一键复制纯文本**（自动清除 `**`、`##` 等所有 Markdown 符号，直接粘贴到 PPT/微信/雨课堂）、**复制带格式教案**（粘贴至 Word/WPS 保留标题与加粗）、以及**一键导出 Word (.doc)**。
3. **无刷新联动与自适应高度**：首页变更院系、专业、章节或侧重点时，通过 `postMessage` 实时同步给嵌入课堂并更新“全屏打开互动课堂”链接；iframe 自动随内容调整高度，消除双重滚动条。
4. **高并发与安全加固**：`/api/generate` 支持流式输出与 IP 限流；SQLite 启用 WAL 模式并在独立线程执行，教师看板轮询时自动对未同步成绩进行 Supabase 补偿上传。
