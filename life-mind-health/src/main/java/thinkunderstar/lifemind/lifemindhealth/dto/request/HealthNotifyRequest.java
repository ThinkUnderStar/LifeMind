package thinkunderstar.lifemind.lifemindhealth.dto.request;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import lombok.Data;

/**
 * 健康提醒入参。
 *
 * <p>调用方是 agent：它在任务链路里判断「该提醒用户测血压了」之后，
 * 调本服务这个接口，由本服务投递 MQ 到 message 服务落库并弹窗。
 * message 服务不需要为健康提醒改任何代码——它只认通用的 NotificationEvent。
 */
@Data
public class HealthNotifyRequest {

    /**
     * 目标用户ID，必填：agent 用内部 token 调用，没有网关身份头
     */
    @NotNull(message = "用户ID不能为空")
    private Long userId;

    /**
     * 通知标题
     */
    @NotBlank(message = "通知标题不能为空")
    private String title;

    /**
     * 通知正文
     */
    @NotBlank(message = "通知内容不能为空")
    private String content;

    /**
     * 关联业务类型：health_check / health_record / emotion_diary
     */
    private String bizType;

    /**
     * 关联业务ID
     */
    private String bizId;

    /**
     * 通知级别：0-普通 1-重要 2-紧急，可空按 1
     */
    private Integer level;

    /**
     * 幂等键后缀：同一件事重复触发时用同一个值，消费端按 eventId 去重
     */
    private String idempotentKey;
}
