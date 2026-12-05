package thinkunderstar.lifemind.lifemindbill.module.pending.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableLogic;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 模块③ 待确认账单：先声明「会有这笔钱进出但还没付」。
 *
 * <p>pending 态可随意改；金额/方向/日期的 1 天锁定窗口从转正那一刻才开始算。
 * 到期确认后 status 改 confirmed 并写 confirmed_bill_id 指向正式账单；
 * 放弃则 status 改 cancelled，从现金流预演中移除但不删除记录。
 */
@Data
@TableName("pending_bill")
public class PendingBill {

    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    private Long userId;

    /** 方向：expense-出账 income-入账 */
    private String direction;

    /** 金额：必填 */
    private BigDecimal amount;

    /** 预计发生日期：默认今天，现金流预演靠它排期 */
    private LocalDate expectedDate;

    /** 用途：非必填，允许后补 */
    private String purpose;

    private String note;

    /** 状态：pending / confirmed / cancelled */
    private String status;

    /** 转正后关联的正式账单ID */
    private Long confirmedBillId;

    /** 来源：web / agent / subscription_sentinel */
    private String source;

    /** 订阅扣款来源的订阅ID；手动记为 null */
    private Long sourceRefId;

    /** 订阅扣款的应扣日（这一期）；与 userId + sourceRefId 一起做幂等 */
    private LocalDate sourcePeriod;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;

    @TableLogic
    private Integer deleted;
}
