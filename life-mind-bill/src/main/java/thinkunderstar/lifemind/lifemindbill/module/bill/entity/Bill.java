package thinkunderstar.lifemind.lifemindbill.module.bill.entity;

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
 * 模块① 账单：正式账单。
 *
 * <p>方向/金额/账单日期在创建后次日 24:00 前可改，之后锁定；
 * 用途/备注/标签永久可补；待确认账单转正时写入本表并回写 confirmed_bill_id。
 * 错账不直接改历史，走红冲：再记一笔反向账，reversal_of 指向原账。
 */
@Data
@TableName("bill")
public class Bill {

    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    /** 归属用户ID：一律取网关注入的身份，拒收前端自报 */
    private Long userId;

    /** 方向：expense-出账 income-入账 */
    private String direction;

    /** 金额：正数存储，方向由 direction 表达 */
    private BigDecimal amount;

    /** 账单归属日期 */
    private LocalDate billDate;

    /** 用途：非必填，允许后补 */
    private String purpose;

    /** 备注 / 标签 */
    private String note;

    /** 来源：web / agent / subscription_sentinel / reversal / pending_confirm */
    private String source;

    /** 红冲关系：本笔是对哪一笔的反向更正，正常账单为 null */
    private Long reversalOf;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;

    @TableLogic
    private Integer deleted;
}
