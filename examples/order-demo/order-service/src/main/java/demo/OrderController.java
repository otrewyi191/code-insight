package demo;

import java.util.Map;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.client.*;
import org.springframework.dao.DuplicateKeyException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

record OrderRequest(
        @NotNull @Pattern(regexp="[a-zA-Z0-9-]{1,40}") String requestId,
        @NotNull @Pattern(regexp="[A-Z0-9-]{1,20}") String sku,
        @Positive int quantity) {}
record Price(int cents) {}

@RestController
@RequestMapping("/api")
class OrderController {
    private static final Logger log = LoggerFactory.getLogger(OrderController.class);
    private final OrderStore store;
    private final RestTemplate http;

    OrderController(OrderStore store, RestTemplate http) {
        this.store = store;
        this.http = http;
    }

    @PostMapping("/orders")
    ResponseEntity<?> submit(@Valid @RequestBody OrderRequest order) {
        String id = order.requestId();
        try {
            store.register(order);
        } catch (DuplicateKeyException e) {
            return ResponseEntity.status(409).body("DUPLICATE_REQUEST");
        }
        // 先提交登记，再发 HTTP 请求，避免等待报价时持有数据库事务。
        Price price;
        try {
            price = http.postForObject("http://quote-api:8000/v1/quote", order, Price.class);
        } catch (HttpClientErrorException e) {
            store.fail(id, "REJECTED");
            return ResponseEntity.unprocessableEntity().body("QUOTE_REJECTED");
        } catch (ResourceAccessException e) {
            log.warn("quote I/O failure requestId={}", id);
            store.fail(id, "UNAVAILABLE");
            return ResponseEntity.status(503).body("QUOTE_UNAVAILABLE");
        } catch (RestClientException e) {
            store.fail(id, "FAILED");
            return ResponseEntity.status(502).body("QUOTE_FAILURE");
        }
        if (price == null || price.cents() <= 0) {
            store.fail(id, "FAILED");
            return ResponseEntity.status(502).body("BAD_QUOTE");
        }
        if (!store.confirm(id, price.cents())) {
            return ResponseEntity.status(409).body("NO_LONGER_PENDING");
        }
        return ResponseEntity.status(201).body(Map.of("requestId", id, "cents", price.cents()));
    }
}
