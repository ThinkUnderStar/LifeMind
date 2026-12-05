package thinkunderstar.lifemind.lifemindbill.module.bill.dto;

import java.math.BigDecimal;

/**
 * 一段日期内的收支汇总。红冲账也计入（原账 + 反向账 + 正确账三笔都在，
 * 净额恰好等于正确金额）——历史不抹除，但统计口径不会错。
 *
 * @param income  收入合计
 * @param expense 支出合计
 * @param balance 结余 = 收入 - 支出
 * @param count   笔数
 */
public record StatisticsResponse(
        BigDecimal income,
        BigDecimal expense,
        BigDecimal balance,
        long count
) {
}
