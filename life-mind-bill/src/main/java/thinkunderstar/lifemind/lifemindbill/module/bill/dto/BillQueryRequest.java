package thinkunderstar.lifemind.lifemindbill.module.bill.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Pattern;

import java.time.LocalDate;

/**
 * 分页查账条件。
 *
 * @param pageNum   页码，从1开始
 * @param pageSize  每页条数，最多 50
 * @param startDate 起始日期（含）
 * @param endDate   结束日期（含）
 * @param direction expense/income 过滤
 */
public record BillQueryRequest(
        @Min(value = 1, message = "页码从1开始")
        Integer pageNum,

        @Min(value = 1, message = "每页至少1条")
        @Max(value = 50, message = "每页最多50条")
        Integer pageSize,

        LocalDate startDate,
        LocalDate endDate,

        @Pattern(regexp = "expense|income", message = "方向只能是 expense 或 income")
        String direction
) {
}
