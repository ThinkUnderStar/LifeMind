package thinkunderstar.lifemind.lifemindhealth.dto.response;

import lombok.Data;

/**
 * agent 内部接口的统一响应外壳。
 *
 * <p>agent 所有接口都返回 {@code Result{code, message, data, timestamp}}，
 * 这里只声明我们关心的三个字段。判断成功与否以 {@code code == 200} 为准，
 * 不能只看 HTTP 状态——agent 的业务失败也是 HTTP 200。
 *
 * @param <T> data 字段的业务类型
 */
@Data
public class AgentResult<T> {

    private Integer code;

    private String message;

    private T data;

    public boolean isSuccess() {
        return code != null && code == 200;
    }
}
