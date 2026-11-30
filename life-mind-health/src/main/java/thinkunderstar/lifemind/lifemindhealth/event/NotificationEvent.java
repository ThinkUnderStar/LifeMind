package thinkunderstar.lifemind.lifemindhealth.event;

import lombok.Data;

/**
 * 服务间通知消息体。
 *
 * <p>字段必须与 message 服务消费端的 {@code NotificationEvent} 逐字对齐：
 * 两边靠 JSON 反序列化对接，少一个字段只是拿到 null，多一个字段会被忽略，
 * 都不会报错——这种「静默不匹配」只能靠人工保证，所以这里把消费端定义的字段原样复制一份。
 *
 * <p>新增字段必须同步到 message 服务的同名类，否则反序列化时会静默拿到 null。
 */
@Data
public class NotificationEvent {

    /**
     * 接收人用户ID
     */
    private Long userId;

    /**
     * 通知类型：本服务固定用 health（健康提醒）
     */
    private String type;

    private String title;

    private String content;

    /**
     * 发送者用户ID，系统通知为 null
     */
    private Long senderId;

    /**
     * 关联业务类型：如 health_record / emotion_diary / health_check
     */
    private String bizType;

    /**
     * 关联业务ID
     */
    private String bizId;

    private String jumpUrl;

    /**
     * 通知级别：0-普通 1-重要 2-紧急
     */
    private Integer level;

    /**
     * 是否需要弹窗提醒：健康提醒恒为 1——到点不出声就等于没提醒
     */
    private Integer needPopup;

    /**
     * 事件幂等键：本服务填 {@code health_{bizType}_{bizId}}，
     * 前缀保证与 schedule 等服务的主键空间不撞车。
     */
    private String eventId;

    /**
     * 扩展数据，JSON 字符串
     */
    private String extra;
}
