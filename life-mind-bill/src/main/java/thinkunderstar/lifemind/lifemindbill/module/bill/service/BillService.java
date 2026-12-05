package thinkunderstar.lifemind.lifemindbill.module.bill.service;

import com.baomidou.mybatisplus.core.metadata.IPage;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillCreateRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillQueryRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillReverseRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillUpdateRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.CashflowPreviewResponse;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.StatisticsResponse;
import thinkunderstar.lifemind.lifemindbill.module.bill.entity.Bill;

import java.time.LocalDate;

/**
 * 模块① 账单业务：记一笔 / 改账 / 红冲 / 详情 / 分页 / 统计 / 现金流预演。
 * 归属校验与 1 天锁定窗口都在实现里统一做。
 */
public interface BillService {

    Result<Bill> create(BillCreateRequest request);

    Result<Bill> update(BillUpdateRequest request);

    /** 红冲：新增反向账 + 正确账，返回正确账。 */
    Result<Bill> reverse(BillReverseRequest request);

    /**
     * 删除一条账单（逻辑删除）。
     *
     * <p>只允许删 24 小时内新增的记录：这个接口是给「刚记错一笔」用的，
     * 更早的账属于历史，纠正要走红冲，不能悄悄抹掉。
     */
    Result<Void> delete(Long id);

    Result<Bill> detail(Long id);

    Result<IPage<Bill>> page(BillQueryRequest request);

    Result<StatisticsResponse> statistics(LocalDate startDate, LocalDate endDate);

    /** 现金流预演：正式账 + 待确认账 + 订阅扣款叠成未来逐日余额。 */
    Result<CashflowPreviewResponse> cashflow(int days);

    /**
     * 指定用户的现金流预演，不依赖登录上下文——余额预警定时任务没有 SecurityContext，
     * 靠这个方法对每个用户跑预演。普通接口走上面的 {@link #cashflow(int)}。
     */
    CashflowPreviewResponse cashflowForUser(Long userId, int days);
}
