package thinkunderstar.lifemind.lifemindbill.util;

import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import thinkunderstar.lifemind.lifemindbill.common.ResultCode;
import thinkunderstar.lifemind.lifemindbill.exception.BusinessException;
import thinkunderstar.lifemind.lifemindbill.security.LifeMindUserDetails;

/** 业务层统一从这里取当前用户，不往 Service 里传 HttpServletRequest。 */
public final class UserContext {

    private UserContext() {
    }

    /** 取当前登录用户ID；身份缺失说明请求没走网关或请求头被剥掉了。 */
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

    /** 取调用方标识 web/agent；来源是审计信息，缺失不该让业务请求失败。 */
    public static String currentClient() {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication == null || !(authentication.getPrincipal() instanceof LifeMindUserDetails details)) {
            return "web";
        }
        String client = details.getClient();
        return client == null || client.isBlank() ? "web" : client;
    }
}
