package thinkunderstar.lifemind.lifemindbill.module.bill.service.impl;

import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.common.ResultCode;
import thinkunderstar.lifemind.lifemindbill.exception.BusinessException;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillCreateRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillQueryRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillReverseRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillUpdateRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.CashflowPreviewResponse;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.StatisticsResponse;
import thinkunderstar.lifemind.lifemindbill.module.bill.entity.Bill;
import thinkunderstar.lifemind.lifemindbill.module.bill.mapper.BillMapper;
import thinkunderstar.lifemind.lifemindbill.module.bill.service.BillService;
import thinkunderstar.lifemind.lifemindbill.module.pending.entity.PendingBill;
import thinkunderstar.lifemind.lifemindbill.module.pending.mapper.PendingBillMapper;
import thinkunderstar.lifemind.lifemindbill.module.subscription.entity.Subscription;
import thinkunderstar.lifemind.lifemindbill.module.subscription.mapper.SubscriptionMapper;
import thinkunderstar.lifemind.lifemindbill.util.UserContext;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 模块① 账单实现。
 *
 * <p><b>1 天锁定窗口</b>：金额/方向/日期只能在「创建当日 + 次日 24:00 前」改，
 * 即 {@code now < createTime.toLocalDate().plusDays(2).atStartOfDay()}。按创建时间算，
 * 不按账单日期——补记账（几天后记上周的账）才有纠错机会。用途/备注不受限，永久可补。
 *
 * <p><b>红冲</b>不抹历史：原账保留，另记一笔反向账（相反方向 + 原金额、reversalOf=原账id）
 * 和一笔正确账（原方向 + 正确金额）。这样「收入-支出」净额变化 = 正确金额 - 原金额，
 * 正好纠正差额，统计口径不会错。
 *
 * <p><b>现金流预演</b>：起始余额 = 今天之前的正式账结余；今天起逐日叠加
 * 当天正式账（billDate）+ 待确认账（expectedDate，pending/confirmed）+ 订阅扣款
 * （active 订阅的 next_charge_date 按周期滚动，窗口内每期都算）。
 */
@Slf4j
@Service
public class BillServiceImpl extends ServiceImpl<BillMapper, Bill> implements BillService {

    /** 锁定窗口天数，Nacos bill.yaml 配 1；这里只做上限兜底 */
    @Value("${life-mind.bill.edit-window-days:1}")
    private int editWindowDays;

    /** 删除窗口：创建后多少小时内允许删。比修改窗口紧，写死在这里，不跟着配置漂 */
    private static final long DELETE_WINDOW_HOURS = 24L;

    private final PendingBillMapper pendingBillMapper;
    private final SubscriptionMapper subscriptionMapper;

    public BillServiceImpl(PendingBillMapper pendingBillMapper, SubscriptionMapper subscriptionMapper) {
        this.pendingBillMapper = pendingBillMapper;
        this.subscriptionMapper = subscriptionMapper;
    }

    @Override
    public Result<Bill> create(BillCreateRequest request) {
        Long userId = UserContext.currentUserId();
        Bill bill = new Bill();
        bill.setUserId(userId);
        bill.setDirection(request.direction());
        bill.setAmount(request.amount());
        bill.setBillDate(request.billDate() == null ? LocalDate.now() : request.billDate());
        bill.setPurpose(request.purpose());
        bill.setNote(request.note());
        bill.setSource(UserContext.currentClient());
        baseMapper.insert(bill);
        log.info("记账成功: userId={} id={} amount={}", userId, bill.getId(), bill.getAmount());
        return Result.success(bill);
    }

    @Override
    public Result<Bill> update(BillUpdateRequest request) {
        Long userId = UserContext.currentUserId();
        Bill bill = owned(request.id(), userId);

        boolean triesCore = request.amount() != null
                || request.direction() != null
                || request.billDate() != null;
        if (triesCore && !withinEditWindow(bill)) {
            throw new BusinessException(ResultCode.FORBIDDEN,
                    "金额、方向、日期已过修改期（创建后次日 24:00 前可改）。"
                            + "如需纠正请走红冲，用途和备注仍可补。");
        }

        if (request.amount() != null) bill.setAmount(request.amount());
        if (request.direction() != null) bill.setDirection(request.direction());
        if (request.billDate() != null) bill.setBillDate(request.billDate());
        if (request.purpose() != null) bill.setPurpose(request.purpose());
        if (request.note() != null) bill.setNote(request.note());
        baseMapper.updateById(bill);
        log.info("改账成功: userId={} id={}", userId, bill.getId());
        return Result.success(bill);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public Result<Bill> reverse(BillReverseRequest request) {
        Long userId = UserContext.currentUserId();
        Bill original = owned(request.id(), userId);
        if (original.getReversalOf() != null) {
            throw new BusinessException(ResultCode.PARAM_ERROR, "红冲账本身不能再红冲。");
        }

        // 反向账：相同金额、相反方向，reversalOf=原账id。source 标 reversal。
        Bill reversal = new Bill();
        reversal.setUserId(userId);
        reversal.setDirection("expense".equals(original.getDirection()) ? "income" : "expense");
        reversal.setAmount(original.getAmount());
        reversal.setBillDate(original.getBillDate());
        reversal.setPurpose("红冲原账 #" + original.getId());
        reversal.setNote(request.reason());
        reversal.setSource("reversal");
        reversal.setReversalOf(original.getId());
        baseMapper.insert(reversal);

        // 正确账：原方向 + 正确金额，reversalOf 也指向原账（标记为更正）。
        Bill corrected = new Bill();
        corrected.setUserId(userId);
        corrected.setDirection(original.getDirection());
        corrected.setAmount(request.correctAmount());
        corrected.setBillDate(original.getBillDate());
        corrected.setPurpose(original.getPurpose());
        corrected.setNote(request.reason());
        corrected.setSource("reversal");
        corrected.setReversalOf(original.getId());
        baseMapper.insert(corrected);

        log.info("红冲成功: userId={} original={} reversal={} corrected={}",
                userId, original.getId(), reversal.getId(), corrected.getId());
        return Result.success(corrected);
    }

    @Override
    public Result<Void> delete(Long id) {
        Long userId = UserContext.currentUserId();
        Bill bill = owned(id, userId);
        if (!withinDeleteWindow(bill)) {
            throw new BusinessException(ResultCode.FORBIDDEN,
                    "只能删除 24 小时内新增的账单。这条创建于 "
                            + (bill.getCreateTime() == null ? "未知时间" : bill.getCreateTime().toLocalDate())
                            + "，属于历史账，要纠正请走红冲。");
        }
        baseMapper.deleteById(id); // 逻辑删除（@TableLogic）
        log.info("删除账单成功: userId={} id={}", userId, id);
        return Result.success();
    }

    @Override
    public Result<Bill> detail(Long id) {
        return Result.success(owned(id, UserContext.currentUserId()));
    }

    @Override
    public Result<IPage<Bill>> page(BillQueryRequest request) {
        Long userId = UserContext.currentUserId();
        int pageNum = request.pageNum() == null ? 1 : request.pageNum();
        int pageSize = request.pageSize() == null ? 50 : request.pageSize();
        IPage<Bill> page = baseMapper.selectPage(
                new Page<>(pageNum, pageSize),
                Wrappers.lambdaQuery(Bill.class)
                        .eq(Bill::getUserId, userId)
                        .ge(request.startDate() != null, Bill::getBillDate, request.startDate())
                        .le(request.endDate() != null, Bill::getBillDate, request.endDate())
                        .eq(request.direction() != null, Bill::getDirection, request.direction())
                        .orderByDesc(Bill::getBillDate)
                        .orderByDesc(Bill::getId)
        );
        return Result.success(page);
    }

    @Override
    public Result<StatisticsResponse> statistics(LocalDate startDate, LocalDate endDate) {
        Long userId = UserContext.currentUserId();
        List<Bill> bills = baseMapper.selectList(Wrappers.lambdaQuery(Bill.class)
                .eq(Bill::getUserId, userId)
                .ge(startDate != null, Bill::getBillDate, startDate)
                .le(endDate != null, Bill::getBillDate, endDate));

        BigDecimal income = BigDecimal.ZERO;
        BigDecimal expense = BigDecimal.ZERO;
        for (Bill bill : bills) {
            if ("income".equals(bill.getDirection())) {
                income = income.add(bill.getAmount());
            } else {
                expense = expense.add(bill.getAmount());
            }
        }
        return Result.success(new StatisticsResponse(income, expense,
                income.subtract(expense), bills.size()));
    }

    @Override
    public Result<CashflowPreviewResponse> cashflow(int days) {
        return Result.success(cashflowForUser(UserContext.currentUserId(), days));
    }

    @Override
    public CashflowPreviewResponse cashflowForUser(Long userId, int days) {
        int window = Math.max(1, Math.min(90, days));
        LocalDate today = LocalDate.now();
        LocalDate end = today.plusDays(window - 1L);

        // 起始余额：今天之前的正式账结余（今天的账在逐日循环里叠加）
        List<Bill> before = baseMapper.selectList(Wrappers.lambdaQuery(Bill.class)
                .eq(Bill::getUserId, userId)
                .lt(Bill::getBillDate, today));
        BigDecimal balance = net(before);

        // 窗口内的正式账
        List<Bill> futureBills = baseMapper.selectList(Wrappers.lambdaQuery(Bill.class)
                .eq(Bill::getUserId, userId)
                .ge(Bill::getBillDate, today)
                .le(Bill::getBillDate, end));
        // 窗口内的待确认账（cancelled 不落）
        List<PendingBill> pendings = pendingBillMapper.selectList(Wrappers.lambdaQuery(PendingBill.class)
                .eq(PendingBill::getUserId, userId)
                .in(PendingBill::getStatus, "pending", "confirmed")
                .ge(PendingBill::getExpectedDate, today)
                .le(PendingBill::getExpectedDate, end));
        // 活跃订阅（扣款日按周期滚动进窗口）
        List<Subscription> subscriptions = subscriptionMapper.selectList(Wrappers.lambdaQuery(Subscription.class)
                .eq(Subscription::getUserId, userId)
                .eq(Subscription::getStatus, "active"));

        Map<LocalDate, BigDecimal> deltaByDate = new LinkedHashMap<>();
        Map<LocalDate, List<String>> notesByDate = new LinkedHashMap<>();
        for (Bill b : futureBills) {
            addDelta(deltaByDate, b.getBillDate(), b.getDirection(), b.getAmount());
            note(notesByDate, b.getBillDate(), b.getPurpose());
        }
        for (PendingBill p : pendings) {
            addDelta(deltaByDate, p.getExpectedDate(), p.getDirection(), p.getAmount());
            note(notesByDate, p.getExpectedDate(), "待确认·" + (p.getPurpose() == null ? "预告" : p.getPurpose()));
        }
        for (Subscription s : subscriptions) {
            rollSubscriptionIntoWindow(s, today, end, deltaByDate, notesByDate);
        }

        List<CashflowPreviewResponse.DayBalance> daysOut = new ArrayList<>();
        List<CashflowPreviewResponse.DayBalance> warnings = new ArrayList<>();
        for (int i = 0; i < window; i++) {
            LocalDate date = today.plusDays(i);
            BigDecimal delta = deltaByDate.getOrDefault(date, BigDecimal.ZERO);
            balance = balance.add(delta);
            String note = String.join("、", notesByDate.getOrDefault(date, List.of()));
            CashflowPreviewResponse.DayBalance day =
                    new CashflowPreviewResponse.DayBalance(date, balance, note.isEmpty() ? null : note);
            daysOut.add(day);
            if (balance.compareTo(BigDecimal.ZERO) < 0) {
                warnings.add(day);
            }
        }
        return new CashflowPreviewResponse(daysOut, warnings);
    }

    /** 把一笔订阅的扣款日按周期滚动，落在 [today, end] 内的每一期都计入（订阅均为支出）。 */
    private void rollSubscriptionIntoWindow(Subscription s, LocalDate today, LocalDate end,
                                            Map<LocalDate, BigDecimal> deltaByDate,
                                            Map<LocalDate, List<String>> notesByDate) {
        if (s.getNextChargeDate() == null || s.getAmount() == null) return;
        LocalDate d = s.getNextChargeDate();
        // 扣款日已过期：向前推进到 >= today，最多推 240 期防止脏数据死循环
        int guard = 0;
        while (d.isBefore(today) && guard++ < 240) {
            d = advance(d, s.getCycle());
        }
        while (!d.isAfter(end)) {
            addDelta(deltaByDate, d, "expense", s.getAmount());
            note(notesByDate, d, "订阅·" + s.getName());
            d = advance(d, s.getCycle());
        }
    }

    /** 按订阅周期推进一个扣款日。 */
    private LocalDate advance(LocalDate d, String cycle) {
        if (cycle == null) return d.plusMonths(1);
        return switch (cycle) {
            case "weekly" -> d.plusWeeks(1);
            case "quarterly" -> d.plusMonths(3);
            case "yearly" -> d.plusYears(1);
            default -> d.plusMonths(1); // monthly
        };
    }

    /** 取本人账单，跨用户访问按「不存在」处理，不泄漏他人数据。 */
    private Bill owned(Long id, Long userId) {
        Bill bill = baseMapper.selectById(id);
        if (bill == null || !userId.equals(bill.getUserId())) {
            throw new BusinessException(ResultCode.NOT_FOUND, "账单不存在。");
        }
        return bill;
    }

    private boolean withinEditWindow(Bill bill) {
        LocalDateTime deadline = bill.getCreateTime().toLocalDate()
                .plusDays(Math.max(1, editWindowDays)).atStartOfDay();
        return LocalDateTime.now().isBefore(deadline);
    }

    /**
     * 删除窗口比修改窗口更紧：从创建那一刻起只给 24 小时。
     *
     * <p>修改用的是自然日（创建当日 + 次日 24:00 前，最长能到 48 小时），
     * 对「改一下备注」够用；删除是把数据从账本里拿走，只给刚记错的那一下。
     */
    private boolean withinDeleteWindow(Bill bill) {
        return bill.getCreateTime() != null
                && LocalDateTime.now().isBefore(bill.getCreateTime().plusHours(DELETE_WINDOW_HOURS));
    }

    private BigDecimal net(List<Bill> bills) {
        BigDecimal sum = BigDecimal.ZERO;
        for (Bill b : bills) {
            sum = sum.add("income".equals(b.getDirection()) ? b.getAmount() : b.getAmount().negate());
        }
        return sum;
    }

    private void addDelta(Map<LocalDate, BigDecimal> map, LocalDate date, String direction, BigDecimal amount) {
        BigDecimal delta = "income".equals(direction) ? amount : amount.negate();
        map.merge(date, delta, BigDecimal::add);
    }

    private void note(Map<LocalDate, List<String>> map, LocalDate date, String text) {
        if (text == null || text.isBlank()) return;
        map.computeIfAbsent(date, k -> new ArrayList<>()).add(text);
    }
}
