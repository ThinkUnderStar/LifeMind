package thinkunderstar.lifemind.lifemindbill.module.subscription.service.impl;

import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.apache.rocketmq.spring.core.RocketMQTemplate;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.pending.entity.PendingBill;
import thinkunderstar.lifemind.lifemindbill.module.pending.mapper.PendingBillMapper;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.ChargeSettleResponse;
import thinkunderstar.lifemind.lifemindbill.module.subscription.entity.Subscription;
import thinkunderstar.lifemind.lifemindbill.module.subscription.mapper.SubscriptionMapper;
import thinkunderstar.lifemind.lifemindbill.module.subscription.service.SubscriptionChargeService;
import thinkunderstar.lifemind.lifemindbill.util.UserContext;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 订阅到点结算实现。
 *
 * <p>每天扫一次：active 且 next_charge_date &lt;= 今天、且不在试用期内的订阅，
 * 各生成一条待确认账（source=subscription_sentinel）并把 nextChargeDate 推进到下一期。
 *
 * <p><b>为什么不直接记账</b>：订阅只是「平台说会扣」，真实扣没扣、扣了多少，
 * 只有用户知道。直接落正式账等于替用户编支出，事后还得红冲。
 *
 * <p><b>幂等三层</b>：
 * <ol>
 *     <li>推进 nextChargeDate —— 同一期处理过就出窗口了；</li>
 *     <li>pending_bill 唯一索引 (user_id, source_ref_id, source_period) —— 并发/重跑兜底；</li>
 *     <li>通知 eventId —— 同一条待确认账重复投递被 notification.event_id 挡住。</li>
 * </ol>
 */
@Slf4j
@Service
public class SubscriptionChargeServiceImpl implements SubscriptionChargeService {

    private static final DateTimeFormatter PERIOD_FMT = DateTimeFormatter.ofPattern("yyyyMMdd");

    private final SubscriptionMapper subscriptionMapper;
    private final PendingBillMapper pendingBillMapper;
    private final RocketMQTemplate rocketMQTemplate;
    private final ObjectMapper objectMapper;

    /** 是否投递站内通知；关掉就只生成待确认账 */
    @Value("${life-mind.bill.notification.enabled:true}")
    private boolean notifyEnabled;

    @Value("${life-mind.bill.notification.topic:life-mind-notification}")
    private String topic;

    @Value("${life-mind.bill.notification.tag:BILL}")
    private String tag;

    public SubscriptionChargeServiceImpl(SubscriptionMapper subscriptionMapper,
                                         PendingBillMapper pendingBillMapper,
                                         RocketMQTemplate rocketMQTemplate,
                                         ObjectMapper objectMapper) {
        this.subscriptionMapper = subscriptionMapper;
        this.pendingBillMapper = pendingBillMapper;
        this.rocketMQTemplate = rocketMQTemplate;
        this.objectMapper = objectMapper;
    }

    /**
     * 每天 00:05 结算（cron 在 Nacos bill.yaml 调）。
     *
     * <p>放凌晨是因为「扣款日当天就该有一条待确认」，用户早上打开就能看到；
     * 若服务当天没启动，下次启动后第一次调度会把漏掉的期一起补上（只补一期，不刷屏）。
     */
    @Scheduled(cron = "${life-mind.subscription.charge-cron:0 5 0 * * ?}")
    public void scheduledSettle() {
        int created = settleAll();
        if (created > 0) {
            log.info("订阅到点结算完成，新增待确认账 {} 条", created);
        }
    }

    @Override
    public int settleAll() {
        List<Subscription> due = subscriptionMapper.selectList(Wrappers.lambdaQuery(Subscription.class)
                .eq(Subscription::getStatus, "active")
                .le(Subscription::getNextChargeDate, LocalDate.now()));
        int created = 0;
        for (Subscription sub : due) {
            try {
                if (settleOne(sub) != null) {
                    created++;
                }
            } catch (Exception e) {
                // 一笔出错不影响其余订阅；下一轮调度会重试这一笔
                log.warn("订阅 {} 结算失败：{}", sub.getId(), e.getMessage());
            }
        }
        return created;
    }

    @Override
    public Result<ChargeSettleResponse> settleMine() {
        Long userId = UserContext.currentUserId();
        LocalDate today = LocalDate.now();
        List<Subscription> due = subscriptionMapper.selectList(Wrappers.lambdaQuery(Subscription.class)
                .eq(Subscription::getUserId, userId)
                .eq(Subscription::getStatus, "active")
                .le(Subscription::getNextChargeDate, today));
        List<Long> ids = new ArrayList<>();
        int generated = 0, skipped = 0;
        for (Subscription sub : due) {
            Long id = settleOne(sub);
            if (id == null) {
                skipped++;
            } else {
                generated++;
                ids.add(id);
            }
        }
        log.info("用户 {} 手动结算：生成 {} 条，跳过 {} 条", userId, generated, skipped);
        return Result.success(new ChargeSettleResponse(generated, skipped, ids));
    }

    /**
     * 处理一笔订阅：生成待确认账 + 推进扣款日 + 发通知。
     *
     * @return 新生成的待确认账ID；命中幂等或还在试用期返回 null
     */
    private Long settleOne(Subscription sub) {
        LocalDate today = LocalDate.now();
        LocalDate due = sub.getNextChargeDate();
        if (due == null || due.isAfter(today)) {
            return null;
        }
        // 试用期内不扣款：trial_end_date 还没到，这一期是试用不是扣费
        if (sub.getTrialEndDate() != null && !sub.getTrialEndDate().isBefore(today)) {
            log.debug("订阅 {} 仍在试用期（{}），跳过扣款", sub.getId(), sub.getTrialEndDate());
            return null;
        }

        PendingBill pending = new PendingBill();
        pending.setUserId(sub.getUserId());
        pending.setDirection("expense");
        pending.setAmount(sub.getAmount());
        // 逾期补跑时不要记成过去的日子，否则现金流预演从今天往后看会漏掉它
        pending.setExpectedDate(due.isBefore(today) ? today : due);
        pending.setPurpose("订阅扣款 · " + sub.getName());
        pending.setNote("订阅 #" + sub.getId() + " 于 " + due + " 应扣 ¥" + sub.getAmount()
                + "，确认后才计入支出");
        pending.setStatus("pending");
        pending.setSource("subscription_sentinel");
        pending.setSourceRefId(sub.getId());
        pending.setSourcePeriod(due);

        Long pendingId;
        try {
            pendingBillMapper.insert(pending);
            pendingId = pending.getId();
        } catch (DuplicateKeyException e) {
            // 这一期已经生成过：说明上一轮插入成功但推进日期失败，这里补推进
            log.info("订阅 {} 第 {} 期已生成过待确认账，跳过", sub.getId(), due);
            advanceToFuture(sub, today);
            return null;
        }

        advanceToFuture(sub, today);
        notifyPending(sub, pendingId, due);

        log.info("订阅到点生成待确认账: userId={} sub={} pending={} amount={} period={}",
                sub.getUserId(), sub.getId(), pendingId, sub.getAmount(), due);
        return pendingId;
    }

    /** 把 nextChargeDate 推进到严格晚于今天的第一个周期日。 */
    private void advanceToFuture(Subscription sub, LocalDate today) {
        LocalDate next = sub.getNextChargeDate() == null ? today : sub.getNextChargeDate();
        int guard = 0;
        do {
            next = advance(next, sub.getCycle());
            guard++;
        } while (!next.isAfter(today) && guard < 500);
        sub.setNextChargeDate(next);
        subscriptionMapper.updateById(sub);
    }

    private LocalDate advance(LocalDate d, String cycle) {
        if (cycle == null) return d.plusMonths(1);
        return switch (cycle) {
            case "weekly" -> d.plusWeeks(1);
            case "quarterly" -> d.plusMonths(3);
            case "yearly" -> d.plusYears(1);
            default -> d.plusMonths(1);
        };
    }

    /**
     * 发一条「待确认」站内通知。
     *
     * <p>{@code needPopup=0}：这是提醒不是打断——用户可能在开车、在开会，
     * 弹窗留给透支这种必须马上知道的事。{@code level=1} 让它进通知列表并带角标。
     * 投递失败只记日志，待确认账已经落库，不因为通知没发出去而回滚业务。
     */
    private void notifyPending(Subscription sub, Long pendingId, LocalDate period) {
        if (!notifyEnabled) {
            return;
        }
        try {
            Map<String, Object> event = new LinkedHashMap<>();
            event.put("userId", sub.getUserId());
            event.put("type", "bill_subscription_due");
            event.put("title", "订阅扣款待确认");
            event.put("content", "「" + sub.getName() + "」今天该扣 ¥" + sub.getAmount()
                    + "，已记成一条待确认账，确认后才会算进支出。");
            event.put("bizType", "bill");
            event.put("bizId", String.valueOf(pendingId));
            event.put("level", 1);
            // 非弹窗：只进通知列表
            event.put("needPopup", 0);
            event.put("eventId", "bill_sub_due_" + sub.getUserId() + "_" + sub.getId()
                    + "_" + period.format(PERIOD_FMT));
            event.put("extra", "{\"subscriptionId\":" + sub.getId()
                    + ",\"pendingId\":" + pendingId
                    + ",\"period\":\"" + period + "\""
                    + ",\"amount\":" + sub.getAmount() + "}");

            rocketMQTemplate.syncSend(topic + ":" + tag, objectMapper.writeValueAsString(event));
        } catch (Exception e) {
            log.warn("订阅扣款通知投递失败（待确认账已生成 id={}）：{}", pendingId, e.getMessage());
        }
    }
}
