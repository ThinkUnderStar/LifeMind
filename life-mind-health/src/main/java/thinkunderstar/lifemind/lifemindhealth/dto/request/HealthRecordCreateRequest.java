package thinkunderstar.lifemind.lifemindhealth.dto.request;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import lombok.Data;

import java.time.LocalDate;

/**
 * 身体状况记录入参。
 *
 * <p>主要由 agent 在聊天里识别到指标后调用，少量来自用户手填。
 * 字段刻意做宽松：指标值统一用字符串，因为血压（"120/80"）和步数（"8000"）
 * 没法用同一个数值类型承载。
 */
@Data
public class HealthRecordCreateRequest {

    /**
     * 归属用户ID。
     *
     * <p>agent 代写时必须显式传：这条请求走的是 agent 持有的内部 token，
     * 没有网关注入的 LifeMind-User-Id 头。前端手填时留空，由服务端从身份头取。
     */
    private Long userId;

    /**
     * 记录日期，可空：留空按今天
     */
    private LocalDate recordDate;

    /**
     * 指标名：weight / blood_pressure / heart_rate / sleep / blood_sugar / step
     */
    @NotBlank(message = "指标名不能为空")
    private String metric;

    /**
     * 指标展示名
     */
    private String metricName;

    /**
     * 指标值
     */
    @NotBlank(message = "指标值不能为空")
    private String value;

    /**
     * 单位
     */
    private String unit;

    /**
     * 用户原话
     */
    private String sourceQuote;

    /**
     * 备注
     */
    private String note;

    /**
     * 数据来源：agent-聊天静默记录 web-手填；留空按当前调用方判定
     */
    private String source;
}
