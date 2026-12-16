# 阶段一：构建产物（含 devDependencies，仅构建期需要）
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# 跳过 vue-tsc 并行包装，镜像里只产出 dist，类型检查留给 CI/本地。
RUN npm run build-only

# 阶段二：只保留静态文件，镜像更小
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
