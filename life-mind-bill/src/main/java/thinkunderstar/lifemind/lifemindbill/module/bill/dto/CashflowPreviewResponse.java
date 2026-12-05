package thinkunderstar.lifemind.lifemindbill.module.bill.dto;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;

/**
 * 现金流预演：把正式账 + 待确认账 + 订阅扣款叠在未来 N 天上，逐日算预计余额。
 *
 * <p>起始余额取「今天之前的正式账结余」；今天起的每一笔正式账按 billDate 落，
 * 待确认账（pending/confirmed 且未逻辑删除）按 expectedDate 落，cancelled 不落；
 * 订阅哨兵的 active 订阅按 next_charge_date 落（若落在窗口内）。
 *
 * @param days     逐日余额
 * @param warnings 预计跌破 0 的日子
 */
public record CashflowPreviewResponse(
        List<DayBalance> days,
        List<DayBalance> warnings
) {
    public record DayBalance(
            LocalDate date,
            BigDecimal balance,
            String note
    ) {
    }
}
