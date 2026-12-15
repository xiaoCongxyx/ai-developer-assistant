import axios from "axios";
import { getAccessToken } from "./authToken";

const request = axios.create({
  baseURL: 'http://127.0.0.1:8000',
  timeout: 10000
})

// 请求拦截器
request.interceptors.request.use(
  config => {
    // 获取 access token
    const token = getAccessToken();
    // 如果 token 存在，则设置 Authorization 头
    if (token) {
      // 设置 Authorization 头
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config
  },
  error => {
    return Promise.reject(error)
  }
)

// 响应拦截器
request.interceptors.response.use(
  response => {
    return response.data
  },
  error => {
    console.error('API Error', error)
    return Promise.reject(error)
  }
)


export default request