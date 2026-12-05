package thinkunderstar.lifemind.lifemindbill.module.subscription.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Pattern;

/** 分页查订阅。status: active/cancelled/expired，不填看全部。 */
public record SubscriptionQueryRequest(
        @Min(value = 1, message = "页码从1开始")
        Integer pageNum,

        @Min(value = 1, message = "每页至少1条")
        @Max(value = 50, message = "每页最多50条")
        Integer pageSize,

        @Pattern(regexp = "active|cancelled|expired", message = "状态只能是 active/cancelled/expired")
        String status,

        String category
) {
}
