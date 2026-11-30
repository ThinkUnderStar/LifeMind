package thinkunderstar.lifemind.lifemindhealth.common;

import lombok.Getter;

/**
 * 统一响应状态码。
 *
 * <p>与 account / message / schedule 服务保持同一套数字，前端只按 {@code code} 判断成功与否。
 */
@Getter
public enum ResultCode {

    /**
     * 操作成功
     */
    SUCCESS(200, "操作成功"),

    /**
     * 操作失败
     */
    ERROR(500, "操作失败"),

    /**
     * 参数校验失败
     */
    PARAM_ERROR(400, "参数校验失败"),

    /**
     * 未登录或登录已过期：请求头缺失 / 非法，说明请求没走网关
     */
    UNAUTHORIZED(401, "未登录或登录已过期"),

    /**
     * 没有操作权限
     */
    FORBIDDEN(403, "没有操作权限"),

    /**
     * 请求的资源不存在
     */
    NOT_FOUND(404, "请求的资源不存在");

    private final Integer code;

    private final String message;

    ResultCode(Integer code, String message) {
        this.code = code;
        this.message = message;
    }
}
