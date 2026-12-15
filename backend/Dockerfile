# 后端 API 镜像：本步只定义怎么构建；进 Compose 编排留下一步。
# 使用 Python 3.12 基础镜像。
FROM python:3.12-slim

# 设置工作目录。
WORKDIR /app

# 先装依赖，利用 Docker 层缓存：requirements 不变则跳过 pip。
# 复制 requirements.txt 文件到工作目录。
COPY requirements.txt .
# 安装依赖。
RUN pip install --no-cache-dir -r requirements.txt

# 再拷业务代码（含 app/ 等）。
# 复制当前目录下的所有文件到工作目录。
COPY . .

# 文档化容器内端口；宿主机映射在 compose / docker run 时再写。
# 暴露 8000 端口。
EXPOSE 8000

# 生产容器一般不加 --reload；热重载给本地开发用。
# 启动 uvicorn 服务器。
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]