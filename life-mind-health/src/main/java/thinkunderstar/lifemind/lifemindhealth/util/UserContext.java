package thinkunderstar.lifemind.lifemindhealth.util;

import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import thinkunderstar.lifemind.lifemindhealth.common.ResultCode;
import thinkunderstar.lifemind.lifemindhealth.exception.BusinessException;
import thinkunderstar.lifemind.lifemindhealth.security.LifeMindUserDetails;

/**
 * 当前登录用户。
 *
 * <p>业务层统一从这里取 userId，不往 Service 里传 HttpServletRequest。
 * {@code HeaderAuthenticationFilter} 已经保证正常请求一定有身份，这里再判一次是兜底。
 */
public final class UserContext {

    private UserContext() {
    }

    /**
     * 取当前登录用户ID。
     *
     * @throws BusinessException 身份缺失（401），说明请求没走网关或请求头被剥掉了
     */
    public static Long currentUserId() {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication == null || !(authentication.getPrincipal() instanceof LifeMindUserDetails details)) {
            throw new BusinessException(ResultCode.UNAUTHORIZED);
        }
        Long userId = details.getUserId();
        if (userId == null) {
            throw new BusinessException(ResultCode.UNAUTHORIZED);
        }
        return userId;
    }

    /**
     * 取本次请求的调用方标识：{@code web} 或 {@code agent}。
     *
     * <p>只给「新建数据时打来源标记」用。身份缺失时按 web 返回而不是抛异常：
     * 来源是审计信息，缺了它不该让整个业务请求失败。
     */
    public static String currentClient() {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication == null || !(authentication.getPrincipal() instanceof LifeMindUserDetails details)) {
            return "web";
        }
        String client = details.getClient();
        return client == null || client.isBlank() ? "web" : client;
    }
}
