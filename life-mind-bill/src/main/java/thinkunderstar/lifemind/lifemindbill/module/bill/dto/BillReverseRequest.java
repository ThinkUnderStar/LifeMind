package thinkunderstar.lifemind.lifemindbill.module.bill.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import java.math.BigDecimal;

/**
 * 红冲：保留原账，另记一笔反向账 + 一笔正确账，两条都留痕。
 *
 * @param id            原账单ID
 * @param correctAmount 正确金额
 * @param reason        红冲原因
 */
public record BillReverseRequest(
        @NotNull(message = "原账单ID不能为空")
        Long id,

        @NotNull(message = "正确金额不能为空")
        @DecimalMin(value = "0.01", message = "金额必须是正数")
        BigDecimal correctAmount,

        @Size(max = 512, message = "原因最多 512 字")
        String reason
) {
}
