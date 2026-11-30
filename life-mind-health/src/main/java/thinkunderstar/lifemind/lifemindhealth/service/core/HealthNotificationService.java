package thinkunderstar.lifemind.lifemindhealth.service.core;

import thinkunderstar.lifemind.lifemindhealth.common.Result;
import thinkunderstar.lifemind.lifemindhealth.dto.request.HealthNotifyRequest;

/**
 * 健康提醒服务。
 *
 * <p>agent 在任务链路里判断该提醒用户时调本服务，
 * 本服务投递 MQ 到 message 服务，由后者落库并让前端弹窗。
 */
public interface HealthNotificationService {

    /**
     * 投递一条健康提醒（弹窗）。
     */
    Result<Void> notify(HealthNotifyRequest request);
}
