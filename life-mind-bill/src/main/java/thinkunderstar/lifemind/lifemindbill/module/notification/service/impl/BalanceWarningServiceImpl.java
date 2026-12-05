package thinkunderstar.lifemind.lifemindbill.module.notification.service.impl;

import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.apache.rocketmq.spring.core.RocketMQTemplate;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.CashflowPreviewResponse;
import thinkunderstar.lifemind.lifemindbill.module.bill.service.BillService;
import thinkunderstar.lifemind.lifemindbill.module.notification.entity.BalanceWarningLog;
import thinkunderstar.lifemind.lifemindbill.module.notification.mapper.BalanceWarningLogMapper;
import thinkunderstar.lifemind.lifemindbill.module.notification.service.BalanceWarningService;
import thinkunderstar.lifemind.lifemindbill.util.UserContext;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 余额不足预警实现。
 *
 * <p>这是一条纯后台链路，没有前端面板：
 * 每天定时对每个用户跑现金流预演 → 逐日比较安全线 → 首次跌破就落一条预警
 * （按日期+级别去重）→ 投一条站内信（topic:tag 来自 bill.yaml），
 * 用户在「通知」页看。投递失败不影响落库，notified 保持 0 待补。
 *
 * <p>通知一律 needPopup=0：预警讲的是「未来某天会跌破」，不是此刻发生的事，
 * 不该弹窗打断用户。
 *
 * <p>定时任务没有 SecurityContext，所以走 {@link BillService#cashflowForUser(Long, int)}。
 */
@Slf4j
@Service
public class BalanceWarningServiceImpl implements BalanceWarningService {

    private final BalanceWarningLogMapper warningLogMapper;
    private final BillService billService;
    private final RocketMQTemplate rocketMQTemplate;
    private final ObjectMapper objectMapper;

    /** 安全线：预计余额低于它就预警 */
    @Value("${life-mind.bill.safety-line:1000}")
    private BigDecimal safetyLine;

    /** 预演窗口：往后看多少天 */
    @Value("${life-mind.bill.notification.warning-days:30}")
    private int warningDays;

    /** 是否尝试投递 MQ；关掉就只落库，由外部拉取 */
    @Value("${life-mind.bill.notification.enabled:true}")
    private boolean notifyEnabled;

    @Value("${life-mind.bill.notification.topic:life-mind-notification}")
    private String topic;

    @Value("${life-mind.bill.notification.tag:BILL}")
    private String tag;

    public BalanceWarningServiceImpl(BalanceWarningLogMapper warningLogMapper,
                                     BillService billService,
                                     RocketMQTemplate rocketMQTemplate,
                                     ObjectMapper objectMapper) {
        this.warningLogMapper = warningLogMapper;
        this.billService = billService;
        this.rocketMQTemplate = rocketMQTemplate;
        this.objectMapper = objectMapper;
    }

    /** 每天 09:00 扫描（cron 可在 bill.yaml 调；默认每天一次，够用且不打扰）。 */
    @Scheduled(cron = "${life-mind.bill.notification.cron:0 0 9 * * ?}")
    public void scheduledScan() {
        int created = scanAllUsers();
        log.info("余额预警定时扫描完成，新增 {} 条", created);
    }

    @Override
    public int scanAllUsers() {
        List<Long> userIds = warningLogMapper.selectAllUserIds();
        int total = 0;
        for (Long userId : userIds) {
            try {
                total += scanUser(userId);
            } catch (Exception e) {
                log.warn("余额预警扫描用户 {} 失败：{}", userId, e.getMessage());
            }
        }
        return total;
    }

    @Override
    public int scanUser(Long userId) {
        CashflowPreviewResponse flow = billService.cashflowForUser(userId, warningDays);
        int created = 0;
        // 只在「首次跌破」时各提醒一次：level 1 首次低于安全线、level 2 首次透支，
        // 避免余额持续偏低时每天刷一条把用户淹掉。
        boolean level1Done = false;
        boolean level2Done = false;
        for (CashflowPreviewResponse.DayBalance day : flow.days()) {
            if (day.balance().compareTo(safetyLine) >= 0) {
                continue;
            }
            int level = day.balance().compareTo(BigDecimal.ZERO) < 0 ? 2 : 1;
            if (level == 2) {
                if (level2Done) {
                    continue;
                }
                level2Done = true;
            } else {
                if (level1Done) {
                    continue;
                }
                level1Done = true;
            }
            String eventKey = day.date() + "#" + level;

            // 去重：同一天同一级别只提醒一次
            BalanceWarningLog exist = warningLogMapper.selectOne(Wrappers.lambdaQuery(BalanceWarningLog.class)
                    .eq(BalanceWarningLog::getUserId, userId)
                    .eq(BalanceWarningLog::getEventKey, eventKey));
            if (exist != null) {
                continue;
            }

            BalanceWarningLog logRow = new BalanceWarningLog();
            logRow.setUserId(userId);
            logRow.setWarningDate(day.date());
            logRow.setBalance(day.balance());
            logRow.setSafetyLine(safetyLine);
            logRow.setLevel(level);
            logRow.setMessage(buildMessage(day));
            logRow.setNotified(0);
            logRow.setEventKey(eventKey);
            warningLogMapper.insert(logRow);
            created++;

            if (notifyEnabled) {
                trySend(logRow);
            }
        }
        if (created > 0) {
            log.info("用户 {} 新增余额预警 {} 条", userId, created);
        }
        return created;
    }

    @Override
    public Result<List<BalanceWarningLog>> listMine(Integer level) {
        Long userId = UserContext.currentUserId();
        LocalDate from = LocalDate.now().minusDays(30);
        List<BalanceWarningLog> rows = warningLogMapper.selectList(
                Wrappers.lambdaQuery(BalanceWarningLog.class)
                        .eq(BalanceWarningLog::getUserId, userId)
                        .ge(BalanceWarningLog::getWarningDate, from)
                        .eq(level != null, BalanceWarningLog::getLevel, level)
                        .orderByDesc(BalanceWarningLog::getWarningDate)
                        .orderByDesc(BalanceWarningLog::getId));
        return Result.success(rows);
    }

    /**
     * 投递 MQ，失败降级：只记日志，不抛出，notified 保持 0。
     *
     * <p>消息体必须按 message 服务的 {@code NotificationEvent} 填全，三个字段缺一不可：
     * {@code type} / {@code title} / {@code content} 都是
     * {@code NotificationServiceImpl.validateNotificationEvent} 的强校验项，少一个就抛
     * BusinessException，消息随后被 RocketMQ 重试到死信队列——表现是「预警落库了，
     * 但通知中心永远收不到」。{@code eventId} 是幂等键，没有它同一条预警重投会落两行。
     */
    private void trySend(BalanceWarningLog row) {
        try {
            boolean severe = row.getLevel() != null && row.getLevel() >= 2;
            Map<String, Object> event = new LinkedHashMap<>();
            event.put("userId", row.getUserId());
            event.put("type", "bill_balance_warning");
            event.put("title", severe ? "余额已透支预警" : "余额不足预警");
            event.put("content", row.getMessage());
            event.put("bizType", "bill");
            event.put("bizId", String.valueOf(row.getId()));
            // 通知级别 0 普通 / 1 重要 / 2 紧急，与预警级别同向
            event.put("level", row.getLevel());
            // 一律不弹窗。余额预警说的是「未来某天会跌破」，不是此刻发生的事，
            // 打断用户没有意义；它的落点是「通知」页，用户自己回看。
            event.put("needPopup", 0);
            // 幂等键：一次业务事件一个键，重复投递被 notification.event_id 唯一索引挡掉
            event.put("eventId", "bill_balance_warning_" + row.getUserId() + "_"
                    + row.getEventKey().replace('#', '_'));
            event.put("extra", "{\"warningDate\":\"" + row.getWarningDate()
                    + "\",\"safetyLine\":" + row.getSafetyLine() + "}");

            rocketMQTemplate.syncSend(topic + ":" + tag, objectMapper.writeValueAsString(event));
            row.setNotified(1);
            warningLogMapper.updateById(row);
        } catch (Exception e) {
            log.warn("余额预警投递 MQ 失败（已落库，notified=0）：{}", e.getMessage());
        }
    }

    private String buildMessage(CashflowPreviewResponse.DayBalance day) {
        if (day.balance().compareTo(BigDecimal.ZERO) < 0) {
            return "预计 " + day.date() + " 余额将变成 " + money(day.balance())
                    + "，已经透支，建议提前安排资金。";
        }
        return "预计 " + day.date() + " 余额降到 " + money(day.balance())
                + "，低于安全线 " + money(safetyLine) + "，留意一下。";
    }

    /** -5000.00 → -¥5000.00：负号提到货币符前面，别写成 ¥-5000.00 */
    private String money(BigDecimal amount) {
        String abs = amount.abs().stripTrailingZeros().toPlainString();
        return (amount.signum() < 0 ? "-¥" : "¥") + abs;
    }
}
