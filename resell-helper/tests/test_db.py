from core import db


def test_init_and_upsert(tmp_path):
    p = db.init_db(tmp_path / "t.db")
    with db.session(p) as c:
        assert db.table_names(c) == ["deals", "listings", "price_stats", "watch"]
        item = dict(source="bunjang", source_id="1", keyword="에어팟 3세대",
                    title="에어팟 3세대 풀박스", price=120000, url="https://x/1")
        a = db.upsert_listing(c, item)
        b = db.upsert_listing(c, {**item, "price": 110000, "status": "예약중"})
        assert a == b
        row = c.execute("SELECT price, status FROM listings WHERE id=?", (a,)).fetchone()
        assert (row["price"], row["status"]) == (110000, "예약중")
