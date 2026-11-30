package thinkunderstar.lifemind.lifemindhealth.exception;

import lombok.Getter;
import thinkunderstar.lifemind.lifemindhealth.common.Result;
import thinkunderstar.lifemind.lifemindhealth.common.ResultCode;

import java.io.Serial;

/**
 * 业务异常。
 *
 * <p>用于在业务代码里主动中断流程（参数不合法、记录不存在等），
 * 由 {@code GlobalExceptionHandler} 统一捕获并转换成 {@link Result}。
 */
@Getter
public class BusinessException extends RuntimeException {

    @Serial
    private static final long serialVersionUID = 1L;

    /**
     * 业务状态码，取自 {@link ResultCode}
     */
    private final Integer code;

    public BusinessException(ResultCode resultCode) {
        super(resultCode.getMessage());
        this.code = resultCode.getCode();
    }

    public BusinessException(ResultCode resultCode, String message) {
        super(message);
        this.code = resultCode.getCode();
    }

    public BusinessException(Integer code, String message) {
        super(message);
        this.code = code;
    }
}
