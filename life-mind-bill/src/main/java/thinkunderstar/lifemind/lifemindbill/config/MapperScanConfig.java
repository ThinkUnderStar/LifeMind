package thinkunderstar.lifemind.lifemindbill.config;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.context.annotation.Configuration;

/**
 * Mapper 扫描：各模块的 mapper 都在 {@code module.<模块>.mapper} 下，
 * 这里统一用通配扫描，新增模块不用再改配置。
 */
@Configuration
@MapperScan("thinkunderstar.lifemind.lifemindbill.module.*.mapper")
public class MapperScanConfig {
}
