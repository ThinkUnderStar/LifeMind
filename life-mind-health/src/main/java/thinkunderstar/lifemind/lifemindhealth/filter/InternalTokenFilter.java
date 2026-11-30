package thinkunderstar.lifemind.lifemindhealth.filter;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import thinkunderstar.lifemind.lifemindhealth.common.Result;

import java.io.IOException;
import java.nio.charset.StandardCharsets;

/**
 * agent 内部接口的共享密钥过滤器。
 *
 * <p>只拦 {@code /internal/**}（不含网关身份头）：agent 用共享密钥
 * {@code X-Internal-Token} 直连，不走用户 JWT，因此没有 LifeMind-User-Id 头。
 *
 * <p>密钥来源：Nacos health.yaml 的 {@code life-mind.health.internal-token}，
 * 与 agent 侧 {@code INTERNAL_API_TOKEN} 是同一个值。留空时 fail-closed 一律拒绝，
 * 与 agent 侧口径一致——绝不允许「没配密钥反而全放行」。
 *
 * <p>两个过滤器如何分工：本过滤器只处理 internal 路径，其余路径交给
 * {@link HeaderAuthenticationFilter} 从网关注入的头恢复身份。
 * {@code /internal/**} 在 HeaderAuthenticationFilter 里被放行，不重复校验。
 */
@Component
public class InternalTokenFilter extends OncePerRequestFilter {

    private static final String INTERNAL_PREFIX = "/internal/";

    private static final String TOKEN_HEADER = "X-Internal-Token";

    private final ObjectMapper objectMapper;

    @Value("${life-mind.health.internal-token:}")
    private String internalToken;

    public InternalTokenFilter(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
    }

    @Override
    protected void doFilterInternal(
            HttpServletRequest request,
            HttpServletResponse response,
            FilterChain filterChain
    ) throws ServletException, IOException {
        String contextPath = request.getContextPath();
        String uri = request.getRequestURI();
        String path = contextPath != null && !contextPath.isEmpty() && uri.startsWith(contextPath)
                ? uri.substring(contextPath.length())
                : uri;

        // 非 internal 路径直接放行，交给身份恢复过滤器处理
        if (!path.startsWith(INTERNAL_PREFIX) && !path.equals("/internal")) {
            filterChain.doFilter(request, response);
            return;
        }

        // fail-closed：没配密钥一律拒绝
        if (internalToken == null || internalToken.isBlank()) {
            writeError(response, HttpServletResponse.SC_UNAUTHORIZED, "内部接口未配置共享密钥");
            return;
        }
        String provided = request.getHeader(TOKEN_HEADER);
        if (provided == null || !provided.equals(internalToken)) {
            writeError(response, HttpServletResponse.SC_UNAUTHORIZED, "内部接口密钥校验失败");
            return;
        }

        filterChain.doFilter(request, response);
    }

    private void writeError(HttpServletResponse response, int status, String message) throws IOException {
        response.setStatus(status);
        response.setCharacterEncoding(StandardCharsets.UTF_8.name());
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.getWriter().write(objectMapper.writeValueAsString(Result.error(status, message)));
    }
}
