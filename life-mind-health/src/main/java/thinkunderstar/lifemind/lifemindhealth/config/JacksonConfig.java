package thinkunderstar.lifemind.lifemindhealth.config;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.JsonDeserializer;
import com.fasterxml.jackson.datatype.jsr310.ser.LocalDateTimeSerializer;
import org.springframework.boot.autoconfigure.jackson.Jackson2ObjectMapperBuilderCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.io.IOException;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;

/**
 * 时间字段的 JSON 格式配置。
 *
 * <p>与 schedule 服务同款：调用方一方面是前端（拼 {@code 2026-11-30 09:30:00}），
 * 另一方面是 agent（模型生成的时间五花八门），因此输出统一为 {@code yyyy-MM-dd HH:mm:ss}，
 * 输入尽量宽容。
 */
@Configuration
public class JacksonConfig {

    public static final DateTimeFormatter OUTPUT_FORMATTER =
            DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    @Bean
    public Jackson2ObjectMapperBuilderCustomizer lifeMindDateTimeCustomizer() {
        return builder -> {
            builder.serializerByType(LocalDateTime.class, new LocalDateTimeSerializer(OUTPUT_FORMATTER));
            builder.deserializerByType(LocalDateTime.class, new LenientLocalDateTimeDeserializer());
        };
    }

    /**
     * 宽容的 {@code LocalDateTime} 反序列化器：ISO、空格分隔、斜杠分隔、纯日期、毫秒时间戳都收。
     */
    static class LenientLocalDateTimeDeserializer extends JsonDeserializer<LocalDateTime> {

        @Override
        public LocalDateTime deserialize(JsonParser parser, DeserializationContext context) throws IOException {
            if (parser.currentToken() != null && parser.currentToken().isNumeric()) {
                long millis = parser.getLongValue();
                return LocalDateTime.ofInstant(Instant.ofEpochMilli(millis), ZoneId.systemDefault());
            }

            String raw = parser.getValueAsString();
            if (raw == null || raw.isBlank()) {
                return null;
            }

            LocalDateTime parsed = parse(raw);
            if (parsed == null) {
                throw context.weirdStringException(raw, LocalDateTime.class,
                        "时间格式无法识别，支持 2026-11-30 09:30:00 / 2026-11-30T09:30:00 / 2026-11-30");
            }
            return parsed;
        }

        private LocalDateTime parse(String raw) {
            String value = raw.trim()
                    .replace('/', '-')
                    .replace('T', ' ')
                    .replaceAll("\\s+", " ");

            int plus = value.indexOf('+');
            if (plus > 10) {
                value = value.substring(0, plus).trim();
            }
            if (value.endsWith("Z")) {
                value = value.substring(0, value.length() - 1).trim();
            }

            String datePart = value;
            String timePart = null;
            int space = value.indexOf(' ');
            if (space > 0) {
                datePart = value.substring(0, space);
                timePart = value.substring(space + 1).trim();
            }

            if (timePart == null && datePart.matches("\\d{12,14}")) {
                return LocalDateTime.ofInstant(
                        Instant.ofEpochMilli(Long.parseLong(datePart)), ZoneId.systemDefault());
            }

            LocalDate date = parseDate(datePart);
            if (date == null) {
                return null;
            }
            if (timePart == null || timePart.isEmpty()) {
                return date.atStartOfDay();
            }

            LocalTime time = parseTime(timePart);
            return time == null ? null : LocalDateTime.of(date, time);
        }

        private LocalDate parseDate(String text) {
            String[] parts = text.split("-");
            if (parts.length != 3) {
                return null;
            }
            try {
                int year = Integer.parseInt(parts[0]);
                int month = Integer.parseInt(parts[1]);
                int day = Integer.parseInt(parts[2]);
                return LocalDate.of(year, month, day);
            } catch (NumberFormatException | java.time.DateTimeException e) {
                return null;
            }
        }

        private LocalTime parseTime(String text) {
            String main = text;
            int dot = text.indexOf('.');
            if (dot > 0) {
                main = text.substring(0, dot);
            }

            String[] parts = main.split(":");
            if (parts.length < 2 || parts.length > 3) {
                return null;
            }
            try {
                int hour = Integer.parseInt(parts[0].trim());
                int minute = Integer.parseInt(parts[1].trim());
                int second = parts.length == 3 ? Integer.parseInt(parts[2].trim()) : 0;
                return LocalTime.of(hour, minute, second);
            } catch (NumberFormatException | java.time.DateTimeException e) {
                return null;
            }
        }
    }
}
