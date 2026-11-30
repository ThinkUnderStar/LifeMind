package thinkunderstar.lifemind.lifemindhealth.service.core.impl;

import lombok.extern.slf4j.Slf4j;
import org.apache.rocketmq.spring.core.RocketMQTemplate;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import thinkunderstar.lifemind.lifemindhealth.common.Result;
import thinkunderstar.lifemind.lifemindhealth.dto.request.HealthNotifyRequest;
import thinkunderstar.lifemind.lifemindhealth.event.NotificationEvent;
import thinkunderstar.lifemind.lifemindhealth.service.core.HealthNotificationService;

/**
 * 健康提醒服务实现。
 *
 * <p>链路：agent 工具 → 本服务 → MQ → message 服务的 NotificationConsumer
 * → notification 表 + needPopup=1 → 前端 pollNotices 弹窗。
 * message 服务不需要为健康提醒改任何代码，它只认通用的 NotificationEvent。
 */
@Slf4j
@Service
public class HealthNotificationServiceImpl implements HealthNotificationService {

    private final RocketMQTemplate rocketMQTemplate;

    @Value("${life-mind.health.notification.topic:life-mind-notification}")
    private String notificationTopic;

    @Value("${life-mind.health.notification.tag:HEALTH}")
    private String notificationTag;

    public HealthNotificationServiceImpl(RocketMQTemplate rocketMQTemplate) {
        this.rocketMQTemplate = rocketMQTemplate;
    }

    @Override
    public Result<Void> notify(HealthNotifyRequest request) {
        NotificationEvent event = new NotificationEvent();
        event.setUserId(request.getUserId());
        // 通知类型固定 health，message 服务靠消息体的 type 字段区分来源
        event.setType("health");
        event.setTitle(request.getTitle());
        event.setContent(request.getContent());
        event.setSenderId(null);
        String bizType = request.getBizType() == null ? "health_check" : request.getBizType();
        event.setBizType(bizType);
        event.setBizId(request.getBizId());
        event.setLevel(request.getLevel() == null ? 1 : request.getLevel());
        // 健康提醒恒为弹窗：到点不出声就等于没提醒
        event.setNeedPopup(1);

        // 幂等键：调用方给了用调用方的，否则按 业务类型_业务ID 拼。
        // 前缀 health_ 保证与 schedule 等服务的主键空间不撞车
        String key = request.getIdempotentKey() != null && !request.getIdempotentKey().isBlank()
                ? request.getIdempotentKey()
                : bizType + "_" + (request.getBizId() == null ? "na" : request.getBizId());
        event.setEventId("health_" + key);

        rocketMQTemplate.convertAndSend(notificationTopic + ":" + notificationTag, event);
        log.info("健康提醒已投递: userId={} title={} eventId={}",
                request.getUserId(), request.getTitle(), event.getEventId());
        return Result.success();
    }
}
