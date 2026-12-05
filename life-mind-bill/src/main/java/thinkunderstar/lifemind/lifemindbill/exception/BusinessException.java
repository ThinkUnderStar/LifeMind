package thinkunderstar.lifemind.lifemindbill.exception;

import lombok.Getter;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.common.ResultCode;

import java.io.Serial;

/**
 * 业务异常：由 {@code GlobalExceptionHandler} 统一转成 {@link Result}。
 */
@Getter
public class BusinessException extends RuntimeException {

    @Serial
    private static final long serialVersionUID = 1L;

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
