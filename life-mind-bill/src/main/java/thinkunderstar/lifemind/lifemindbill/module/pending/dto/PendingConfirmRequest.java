package thinkunderstar.lifemind.lifemindbill.module.pending.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import java.math.BigDecimal;

/**
 * 转正：钱真的付了/到账了，pending → confirmed 并写一条正式账单。
 *
 * @param id           待确认账单ID
 * @param actualAmount 实际金额，不填按预告金额
 * @param note         确认时补的备注
 */
public record PendingConfirmRequest(
        @NotNull(message = "待确认账单ID不能为空")
        Long id,

        @DecimalMin(value = "0.01", message = "金额必须是正数")
        BigDecimal actualAmount,

        @Size(max = 512, message = "备注最多 512 字")
        String note
) {
}
