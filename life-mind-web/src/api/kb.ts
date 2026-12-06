/**
 * 会话知识库。四个接口都在 agent 侧（`/life-mind/agent/v1/kb/**`），
 * 不经 Java、也不新增网关路由——网关按前缀整体转发，JWT 过滤器只读请求头，
 * multipart 能原样透传（头像上传已验证过同一条路径）。
 *
 * 上传没有复用 http.ts 的 `upload()`：那个不带超时控制，而这里后端是同步解析 + 嵌入，
 * 大文件要几十秒。这里自己带 AbortController，超时就断开，让用户看到「超时」
 * 而不是永远转圈（文件仍可能已在后端入库，刷新列表即可核对）。
 */
import { ApiError, BASE, SERVICE, del, get, notifyUnauthorized, put, qs, readToken, statusHint } from './http'
import type { ApiResult, KbDocument, KbInfo, KbOverview } from '../core/types'

export function getKnowledgeBase(conversationId: number): Promise<KbOverview> {
  return get<KbOverview>(`${SERVICE.agent}/v1/kb/documents`, { conversation_id: conversationId })
}

/** 切换本会话是否关联知识库；只翻标志位，文件不动 */
export function setKnowledgeBaseEnabled(conversationId: number, enabled: boolean): Promise<KbInfo> {
  return put<KbInfo>(
    `${SERVICE.agent}/v1/kb/enabled${qs({ conversation_id: conversationId, enabled })}`,
  )
}

export async function uploadKnowledgeDocument(
  conversationId: number,
  file: File,
  timeoutMs = 300_000,
): Promise<KbDocument> {
  const form = new FormData()
  form.append('conversation_id', String(conversationId))
  form.append('file', file, file.name)

  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), timeoutMs)
  try {
    const token = readToken()
    const res = await fetch(`${BASE}${SERVICE.agent}/v1/kb/upload`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
      signal: controller.signal,
    })
    if (res.status === 401) {
      notifyUnauthorized()
      throw new ApiError(401, '登录已过期，请重新登录')
    }
    // 不能直接 res.json()：nginx 拒掉大请求时回的是 HTML 错误页，
    // 解析失败只会抛「Unexpected token '<'」，用户完全看不出是「文件太大」
    const text = await res.text()
    let payload: ApiResult<KbDocument>
    try {
      payload = JSON.parse(text) as ApiResult<KbDocument>
    } catch {
      throw new ApiError(res.status, statusHint(res.status))
    }
    if (payload.code !== 200) {
      // 网关 503 这类应答只有状态码、没有 message，别退化成一句「上传失败」
      const hint = payload.message || statusHint(res.status >= 400 ? res.status : payload.code)
      throw new ApiError(payload.code, hint)
    }
    return payload.data
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiError(0, '解析超时了，刷新列表看看文件有没有入库')
    }
    throw error
  } finally {
    window.clearTimeout(timer)
  }
}

export function deleteKnowledgeDocument(conversationId: number, documentId: number): Promise<void> {
  return del<void>(
    `${SERVICE.agent}/v1/kb/document/${documentId}${qs({ conversation_id: conversationId })}`,
  )
}

export function clearKnowledgeBase(conversationId: number): Promise<void> {
  return del<void>(`${SERVICE.agent}/v1/kb/all${qs({ conversation_id: conversationId })}`)
}
