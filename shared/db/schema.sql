CREATE TABLE IF NOT EXISTS draw_results (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    game_type    TEXT    NOT NULL,
    draw_no      INTEGER NOT NULL,
    draw_date    TEXT    NOT NULL,
    numbers      TEXT    NOT NULL,
    bonus_number TEXT    DEFAULT NULL,
    created_at   TEXT    DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (game_type, draw_no)
);

CREATE INDEX IF NOT EXISTS idx_draw_results_game_type ON draw_results (game_type);
CREATE INDEX IF NOT EXISTS idx_draw_results_draw_date ON draw_results (draw_date);
