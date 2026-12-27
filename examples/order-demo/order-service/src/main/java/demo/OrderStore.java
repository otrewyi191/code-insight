package demo;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.scheduling.annotation.Scheduled;

@Service
class OrderStore {
    private final JdbcTemplate db;
    OrderStore(JdbcTemplate db) { this.db = db; }

    @Transactional
    public void register(OrderRequest input) {
        db.update("INSERT INTO orders(request_id,sku,quantity,status) VALUES (?,?,?,'PENDING')",
                input.requestId(), input.sku(), input.quantity());
    }

    @Transactional
    public boolean confirm(String id, int cents) {
        int changed = db.update("UPDATE orders SET status='CONFIRMED' WHERE request_id=? AND status='PENDING'", id);
        if (changed == 0) return false;
        db.update("INSERT INTO quotes(request_id,cents) VALUES (?,?)", id, cents);
        return true;
    }

    @Transactional
    public void fail(String id, String state) {
        db.update("UPDATE orders SET status=? WHERE request_id=? AND status='PENDING'", state, id);
    }

    @Scheduled(fixedDelay = 60000)
    public void expirePending() {
        db.update("UPDATE orders SET status='EXPIRED' WHERE status='PENDING' AND created_at < now() - interval '5 minutes'");
    }
}
