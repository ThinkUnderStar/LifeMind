package thinkunderstar.lifemind.lifemindbill.filter;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.security.LifeMindUserDetails;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.List;

/**
 * 身份恢复过滤器：不重复验证 JWT，只从网关注入的 Header 还原身份。
 *
 * <p>依赖请求头（由网关注入，前端自报的一律不收）：
 * <ul>
 *     <li>LifeMind-User-Id      用户 ID（必需）</li>
 *     <li>LifeMind-User-Roles   角色，逗号分隔（必需）</li>
 *     <li>LifeMind-User-Scopes  权限，逗号分隔（必需）</li>
 *     <li>LifeMind-Client       调用方标识（可选）：web-前端 agent-智能体，缺省按 web</li>
 * </ul>
 *
 * <p>本服务只在内网部署，公网访问必须经过网关，否则攻击者可伪造 Header 绕过认证。
 */
@Component
public class HeaderAuthenticationFilter extends OncePerRequestFilter {

    private static final String ERROR_PATH = "/error";
    private static final String CLIENT_HEADER = "LifeMind-Client";
    private static final String SOURCE_WEB = "web";
    private static final String SOURCE_AGENT = "agent";

    private final ObjectMapper objectMapper;

    public HeaderAuthenticationFilter(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
    }

    @Override
    protected void doFilterInternal(
            HttpServletRequest request,
            HttpServletResponse response,
            FilterChain filterChain
    ) throws ServletException, IOException {
        String uri = request.getRequestURI();
        // context-path 是 /life-mind/bill，getRequestURI() 带前缀，先剥掉再比
        String contextPath = request.getContextPath();
        String path = contextPath != null && !contextPath.isEmpty() && uri.startsWith(contextPath)
                ? uri.substring(contextPath.length())
                : uri;
        if (ERROR_PATH.equals(path)) {
            filterChain.doFilter(request, response);
            return;
        }

        String userIdHeader = request.getHeader("LifeMind-User-Id");
        if (userIdHeader == null) {
            writeError(response, HttpServletResponse.SC_UNAUTHORIZED, "缺少身份信息，请通过网关访问");
            return;
        }

        Long userId;
        try {
            userId = Long.parseLong(userIdHeader);
        } catch (NumberFormatException e) {
            writeError(response, HttpServletResponse.SC_BAD_REQUEST, "用户身份不合法");
            return;
        }

        String roles = request.getHeader("LifeMind-User-Roles");
        String scopes = request.getHeader("LifeMind-User-Scopes");
        if (roles == null || scopes == null) {
            writeError(response, HttpServletResponse.SC_UNAUTHORIZED, "缺少身份信息，请通过网关访问");
            return;
        }

        LifeMindUserDetails userDetails = new LifeMindUserDetails();
        userDetails.setUserId(userId);
        userDetails.setUsername("username");
        userDetails.setPassword("password");
        userDetails.setClient(resolveClient(request));

        Collection<GrantedAuthority> grantedAuthorities = new ArrayList<>();
        roleList(roles).forEach(role -> grantedAuthorities.add(new SimpleGrantedAuthority(role)));
        roleList(scopes).forEach(scope -> grantedAuthorities.add(new SimpleGrantedAuthority(scope)));
        userDetails.setAuthorities(grantedAuthorities);

        UsernamePasswordAuthenticationToken authRequest
                = new UsernamePasswordAuthenticationToken(userDetails, null, userDetails.getAuthorities());
        SecurityContextHolder.getContext().setAuthentication(authRequest);
        filterChain.doFilter(request, response);
    }

    private List<String> roleList(String header) {
        return Arrays.asList(header.split(","));
    }

    /** 只有明确写了 agent 才算 agent，其余一律按 web。 */
    private String resolveClient(HttpServletRequest request) {
        String client = request.getHeader(CLIENT_HEADER);
        if (client == null) {
            return SOURCE_WEB;
        }
        return SOURCE_AGENT.equalsIgnoreCase(client.trim()) ? SOURCE_AGENT : SOURCE_WEB;
    }

    private void writeError(HttpServletResponse response, int status, String message) throws IOException {
        response.setStatus(status);
        response.setCharacterEncoding(StandardCharsets.UTF_8.name());
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.getWriter().write(objectMapper.writeValueAsString(Result.error(status, message)));
    }
}
