package thinkunderstar.lifemind.lifemindbill.module.subscription.service.impl;

import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.common.ResultCode;
import thinkunderstar.lifemind.lifemindbill.exception.BusinessException;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionAlert;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionCreateRequest;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionQueryRequest;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionScanResponse;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionUpdateRequest;
import thinkunderstar.lifemind.lifemindbill.module.subscription.entity.Subscription;
import thinkunderstar.lifemind.lifemindbill.module.subscription.mapper.SubscriptionMapper;
import thinkunderstar.lifemind.lifemindbill.module.subscription.service.SubscriptionService;
import thinkunderstar.lifemind.lifemindbill.util.UserContext;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;

/**
 * 模块② 订阅哨兵实现。
 *
 * <p>扫描只做两件事，都直接读用户自己填的日期，不猜：
 * <ul>
 *     <li>试用将到期：trial_end_date ∈ [today, today+upcomingDays]；</li>
 *     <li>即将扣款：next_charge_date ∈ [today, today+upcomingDays]。</li>
 * </ul>
 * 「涨价」和「闲置」已删除：前者要系统自己记住上次扣了多少，后者要推断「多久没用」，
 * 都是用户没设过的判断，误报成本高于收益。
 *
 * <p>真正到扣款日时不在这里处理——见 {@code SubscriptionChargeService}：
 * 它生成一条待确认账 + 一条站内通知，用户确认后才落正式账单。
 */
@Slf4j
@Service
public class SubscriptionServiceImpl extends ServiceImpl<SubscriptionMapper, Subscription>
        implements SubscriptionService {

    /** 即将扣款 / 试用到期的提前提醒天数 */
    @Value("${life-mind.subscription.upcoming-days:7}")
    private int upcomingDays;

    @Override
    public Result<Subscription> create(SubscriptionCreateRequest request) {
        Long userId = UserContext.currentUserId();
        Subscription item = new Subscription();
        item.setUserId(userId);
        item.setName(request.name());
        item.setAmount(request.amount());
        item.setCurrency(request.currency() == null ? "CNY" : request.currency());
        item.setCycle(request.cycle());
        item.setNextChargeDate(request.nextChargeDate());
        item.setTrialEndDate(request.trialEndDate());
        item.setCategory(request.category());
        item.setNote(request.note());
        item.setStatus("active");
        item.setSource(UserContext.currentClient());
        baseMapper.insert(item);
        log.info("新增订阅: userId={} id={} name={}", userId, item.getId(), item.getName());
        return Result.success(item);
    }

    @Override
    public Result<Subscription> update(SubscriptionUpdateRequest request) {
        Long userId = UserContext.currentUserId();
        Subscription item = owned(request.id(), userId);
        if (request.name() != null) item.setName(request.name());
        if (request.amount() != null) item.setAmount(request.amount());
        if (request.currency() != null) item.setCurrency(request.currency());
        if (request.cycle() != null) item.setCycle(request.cycle());
        if (request.nextChargeDate() != null) item.setNextChargeDate(request.nextChargeDate());
        if (request.trialEndDate() != null) item.setTrialEndDate(request.trialEndDate());
        if (request.category() != null) item.setCategory(request.category());
        if (request.status() != null) item.setStatus(request.status());
        if (request.note() != null) item.setNote(request.note());
        baseMapper.updateById(item);
        log.info("改订阅: userId={} id={}", userId, item.getId());
        return Result.success(item);
    }

    @Override
    public Result<Subscription> cancel(Long id) {
        Long userId = UserContext.currentUserId();
        Subscription item = owned(id, userId);
        if (!"cancelled".equals(item.getStatus())) {
            item.setStatus("cancelled");
            baseMapper.updateById(item);
        }
        log.info("取消订阅: userId={} id={}", userId, item.getId());
        return Result.success(item);
    }

    @Override
    public Result<Subscription> renew(Long id) {
        Long userId = UserContext.currentUserId();
        Subscription item = owned(id, userId);
        LocalDate next = item.getNextChargeDate() == null ? LocalDate.now() : item.getNextChargeDate();
        do {
            next = advance(next, item.getCycle());
        } while (!next.isAfter(LocalDate.now()));
        item.setNextChargeDate(next);
        baseMapper.updateById(item);
        log.info("跳过本期: userId={} id={} next={}", userId, item.getId(), next);
        return Result.success(item);
    }

    @Override
    public Result<Subscription> detail(Long id) {
        return Result.success(owned(id, UserContext.currentUserId()));
    }

    @Override
    public Result<IPage<Subscription>> page(SubscriptionQueryRequest request) {
        Long userId = UserContext.currentUserId();
        int pageNum = request.pageNum() == null ? 1 : request.pageNum();
        int pageSize = request.pageSize() == null ? 50 : request.pageSize();
        IPage<Subscription> page = baseMapper.selectPage(
                new Page<>(pageNum, pageSize),
                Wrappers.lambdaQuery(Subscription.class)
                        .eq(Subscription::getUserId, userId)
                        .eq(request.status() != null, Subscription::getStatus, request.status())
                        .eq(request.category() != null, Subscription::getCategory, request.category())
                        .orderByAsc(Subscription::getNextChargeDate)
                        .orderByDesc(Subscription::getId)
        );
        return Result.success(page);
    }

    @Override
    public Result<Void> delete(Long id) {
        Long userId = UserContext.currentUserId();
        owned(id, userId); // 归属校验
        baseMapper.deleteById(id); // 逻辑删除（@TableLogic）
        log.info("删除订阅: userId={} id={}", userId, id);
        return Result.success();
    }

    @Override
    public Result<SubscriptionScanResponse> scan() {
        Long userId = UserContext.currentUserId();
        LocalDate today = LocalDate.now();
        LocalDate upcomingUntil = today.plusDays(Math.max(1, upcomingDays));

        List<Subscription> active = baseMapper.selectList(Wrappers.lambdaQuery(Subscription.class)
                .eq(Subscription::getUserId, userId)
                .eq(Subscription::getStatus, "active"));

        List<SubscriptionAlert> alerts = new ArrayList<>();
        int trialEnding = 0, upcomingCharge = 0;
        BigDecimal monthlyTotal = BigDecimal.ZERO;

        for (Subscription s : active) {
            monthlyTotal = monthlyTotal.add(monthly(s));

            // 试用将到期
            if (s.getTrialEndDate() != null
                    && !s.getTrialEndDate().isBefore(today)
                    && !s.getTrialEndDate().isAfter(upcomingUntil)) {
                long days = ChronoUnit.DAYS.between(today, s.getTrialEndDate());
                alerts.add(new SubscriptionAlert(s.getId(), s.getName(), "trial_ending",
                        "「" + s.getName() + "」试用还剩 " + days + " 天到期，到期将按 ¥" + s.getAmount() + " 扣费",
                        s.getTrialEndDate(), s.getAmount()));
                trialEnding++;
            }

            // 即将扣款
            if (s.getNextChargeDate() != null
                    && !s.getNextChargeDate().isBefore(today)
                    && !s.getNextChargeDate().isAfter(upcomingUntil)) {
                long days = ChronoUnit.DAYS.between(today, s.getNextChargeDate());
                String when = days == 0 ? "今天" : days + " 天后（" + s.getNextChargeDate() + "）";
                alerts.add(new SubscriptionAlert(s.getId(), s.getName(), "upcoming_charge",
                        "「" + s.getName() + "」将在 " + when + " 扣款 ¥" + s.getAmount()
                                + "，到时会生成一条待确认账等你确认",
                        s.getNextChargeDate(), s.getAmount()));
                upcomingCharge++;
            }
        }

        return Result.success(new SubscriptionScanResponse(
                alerts, trialEnding, upcomingCharge,
                monthlyTotal.setScale(2, RoundingMode.HALF_UP)));
    }

    /** 按周期折算月度金额，用于「你每月订阅一共花多少」。 */
    private BigDecimal monthly(Subscription s) {
        if (s.getAmount() == null) return BigDecimal.ZERO;
        return switch (s.getCycle() == null ? "monthly" : s.getCycle()) {
            case "weekly" -> s.getAmount().multiply(BigDecimal.valueOf(4.33));
            case "quarterly" -> s.getAmount().divide(BigDecimal.valueOf(3), 2, RoundingMode.HALF_UP);
            case "yearly" -> s.getAmount().divide(BigDecimal.valueOf(12), 2, RoundingMode.HALF_UP);
            default -> s.getAmount(); // monthly
        };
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

    private Subscription owned(Long id, Long userId) {
        Subscription item = baseMapper.selectById(id);
        if (item == null || !userId.equals(item.getUserId())) {
            throw new BusinessException(ResultCode.NOT_FOUND, "订阅不存在。");
        }
        return item;
    }
}
