package thinkunderstar.lifemind.lifemindbill.module.notification.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import org.apache.ibatis.annotations.Select;
import org.springframework.stereotype.Repository;
import thinkunderstar.lifemind.lifemindbill.module.notification.entity.BalanceWarningLog;

import java.util.List;

@Repository
public interface BalanceWarningLogMapper extends BaseMapper<BalanceWarningLog> {

    /**
     * 所有有账本数据的用户ID：正式账、待确认账、订阅三张表取并集。
     * 余额预警定时任务据此遍历用户，不依赖任何登录上下文。
     */
    @Select("SELECT DISTINCT user_id FROM bill "
            + "UNION SELECT DISTINCT user_id FROM pending_bill "
            + "UNION SELECT DISTINCT user_id FROM subscription")
    List<Long> selectAllUserIds();
}
