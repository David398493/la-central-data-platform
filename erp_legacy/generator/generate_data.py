"""
Data generator for the Abarrotes La Central legacy ERP (simulated).

Two modes:

    python generate_data.py seed --days 90     # catalog + 90 days of history
    python generate_data.py day                 # one more business day

Every simulated day produces new sales and also the kind of changes a real
ERP has, so that incremental extraction (DATA-004) and snapshots (DATA-010)
have something to catch:

    - price changes (the ERP overwrites the price: no history)
    - sale cancellations (an UPDATE of the status, not a delete)
    - customers that change their phone number, new customers, deactivations
    - inventory that goes down with each sale and is restocked at night

All timestamps are simulated: a row changed on "March 3rd" gets
updated_at = March 3rd, even if the script runs today.
"""

from __future__ import annotations

import argparse
import os
import random
import string
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from faker import Faker

# ---------------------------------------------------------------------------
# Static catalog (fictional brands)
# ---------------------------------------------------------------------------
BRANCHES = [
    ("La Central Guadalajara Centro", "Guadalajara", "Jalisco"),
    ("La Central Zapopan", "Zapopan", "Jalisco"),
    ("La Central Tlaquepaque", "San Pedro Tlaquepaque", "Jalisco"),
    ("La Central Tonalá", "Tonalá", "Jalisco"),
]

BRANDS = ["Del Campo", "La Abuela", "Sol de Jalisco", "Doña Rosa",
          "Montaña Azul", "Buen Día", "El Ranchito", "Marca Central"]

# category -> [(product name, unit, base price MXN)]
CATALOG = {
    "Abarrotes": [("Arroz 1 kg", "PZA", 32), ("Frijol negro 1 kg", "PZA", 38),
                  ("Azúcar estándar 1 kg", "PZA", 30), ("Aceite vegetal 1 L", "PZA", 45),
                  ("Harina de maíz 1 kg", "PZA", 24), ("Pasta para sopa 200 g", "PZA", 11),
                  ("Atún en agua 140 g", "PZA", 22), ("Sal refinada 1 kg", "PZA", 14)],
    "Bebidas": [("Refresco de cola 600 ml", "PZA", 19), ("Refresco de cola 2 L", "PZA", 38),
                ("Agua natural 1 L", "PZA", 12), ("Jugo de naranja 1 L", "PZA", 29),
                ("Bebida energética 473 ml", "PZA", 35)],
    "Lácteos": [("Leche entera 1 L", "PZA", 27), ("Yogur bebible 250 g", "PZA", 14),
                ("Queso panela 400 g", "PZA", 68), ("Crema ácida 200 ml", "PZA", 21),
                ("Mantequilla 90 g", "PZA", 25)],
    "Botanas": [("Papas fritas 45 g", "PZA", 18), ("Cacahuates salados 100 g", "PZA", 16),
                ("Palomitas para microondas 80 g", "PZA", 15), ("Totopos 200 g", "PZA", 26)],
    "Dulcería": [("Chocolate de leche 40 g", "PZA", 17), ("Gomitas 100 g", "PZA", 15),
                 ("Galletas surtidas 120 g", "PZA", 19), ("Paleta de caramelo", "PZA", 4)],
    "Limpieza": [("Detergente en polvo 1 kg", "PZA", 42), ("Jabón de barra 200 g", "PZA", 16),
                 ("Cloro 1 L", "PZA", 18), ("Limpiador multiusos 1 L", "PZA", 28),
                 ("Lavatrastes líquido 750 ml", "PZA", 33)],
    "Cuidado personal": [("Shampoo 400 ml", "PZA", 52), ("Papel higiénico 4 rollos", "PAQ", 36),
                         ("Pasta dental 100 ml", "PZA", 29), ("Jabón de tocador 150 g", "PZA", 17)],
    "Panadería": [("Pan de caja 680 g", "PZA", 48), ("Tortillas de harina 10 pzas", "PAQ", 30),
                  ("Pan dulce surtido 6 pzas", "PAQ", 45)],
    "Enlatados": [("Chiles jalapeños 220 g", "PZA", 18), ("Elote amarillo 220 g", "PZA", 17),
                  ("Frijoles refritos 430 g", "PZA", 23), ("Sardinas en tomate 425 g", "PZA", 34)],
}

STORE_PREFIXES = ["Abarrotes", "Tienda", "Miscelánea", "Minisúper", "Depósito"]
PAYMENT_METHODS = (["EFECTIVO", "TRANSFERENCIA", "CREDITO"], [0.5, 0.3, 0.2])
CASE_SIZES = [1, 2, 3, 6, 6, 12, 12, 24]      # stores buy by the case
REORDER_POINT = 80
CENT = Decimal("0.01")


def money(value: float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute))


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------
def connect() -> psycopg.Connection:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    try:
        return psycopg.connect(
            host=os.getenv("PGHOST", "localhost"),
            port=int(os.getenv("ERP_PORT", "5433")),
            dbname=os.getenv("ERP_DB", "erp_lacentral"),
            user=os.getenv("ERP_ADMIN_USER", "erp_admin"),
            password=os.getenv("ERP_ADMIN_PASSWORD"),
            options="-c search_path=erp",
        )
    except psycopg.OperationalError as exc:
        sys.exit(f"Could not connect to the ERP database. Is the container running?\n{exc}")


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------
@dataclass
class Product:
    producto_id: int
    precio: Decimal
    costo: Decimal
    popularity: float


class ErpSimulator:
    def __init__(self, conn: psycopg.Connection, rng_seed: int):
        self.conn = conn
        self.rng = random.Random(rng_seed)
        self.fake = Faker("es_MX")
        self.fake.seed_instance(rng_seed)
        self.products: dict[int, Product] = {}
        self.stock: dict[tuple[int, int], int] = {}
        self.customers: dict[int, int] = {}          # cliente_id -> sucursal_id (active only)

    # ----- helpers --------------------------------------------------------
    def _rfc(self) -> str:
        letters = "".join(self.rng.choices(string.ascii_uppercase, k=4))
        birth = self.fake.date_of_birth(minimum_age=25, maximum_age=70)
        tail = "".join(self.rng.choices(string.ascii_uppercase + string.digits, k=3))
        return f"{letters}{birth:%y%m%d}{tail}"

    def _phone(self) -> str:
        return "33" + "".join(self.rng.choices(string.digits, k=8))

    def _new_customer_row(self, sucursal_id: int, city: str, state: str, created: datetime):
        contact = self.fake.name()
        store = f"{self.rng.choice(STORE_PREFIXES)} {self.fake.first_name()}"
        return (store, contact, self._rfc(), self._phone(), self.fake.free_email(),
                city, state, sucursal_id, created, created)

    # ----- loading state (used by "day" mode) ------------------------------
    def load_state(self) -> None:
        with self.conn.cursor() as cur:
            cur.execute("SELECT producto_id, precio_venta, costo FROM productos WHERE activo")
            for pid, price, cost in cur.fetchall():
                # Popularity is not stored in the ERP; derive it deterministically.
                popularity = random.Random(pid).paretovariate(1.5)
                self.products[pid] = Product(pid, price, cost, popularity)
            cur.execute("SELECT sucursal_id, producto_id, existencia FROM inventario")
            self.stock = {(s, p): q for s, p, q in cur.fetchall()}
            cur.execute("SELECT cliente_id, sucursal_id FROM clientes WHERE activo")
            self.customers = dict(cur.fetchall())

    # ----- seed: catalog ---------------------------------------------------
    def create_catalog(self, start: date, n_customers: int) -> None:
        opened = at(start - timedelta(days=365 * 6), 9)
        with self.conn.cursor() as cur:
            branches = []
            for i, (name, city, state) in enumerate(BRANCHES):
                created = opened + timedelta(days=400 * i)
                cur.execute(
                    """INSERT INTO sucursales (nombre, ciudad, estado, fecha_apertura, created_at, updated_at)
                       VALUES (%s, %s, %s, %s, %s, %s) RETURNING sucursal_id""",
                    (name, city, state, created.date(), created, created))
                branches.append((cur.fetchone()[0], city, state))

            for cat_name, items in CATALOG.items():
                cur.execute(
                    """INSERT INTO categorias (nombre, created_at, updated_at)
                       VALUES (%s, %s, %s) RETURNING categoria_id""",
                    (cat_name, opened, opened))
                cat_id = cur.fetchone()[0]
                seq = 0
                for item, unit, base_price in items:
                    for brand in self.rng.sample(BRANDS, k=self.rng.choice([2, 2, 3])):
                        seq += 1
                        price = money(base_price * self.rng.uniform(0.85, 1.25))
                        cost = money(float(price) * self.rng.uniform(0.65, 0.85))
                        created = at(start - timedelta(days=self.rng.randint(60, 900)), 8)
                        cur.execute(
                            """INSERT INTO productos (sku, nombre, marca, categoria_id, unidad,
                                                      precio_venta, costo, created_at, updated_at)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING producto_id""",
                            (f"LC-{cat_id:02d}{seq:04d}", f"{item} {brand}", brand, cat_id, unit,
                             price, cost, created, created))
                        pid = cur.fetchone()[0]
                        self.products[pid] = Product(pid, price, cost, random.Random(pid).paretovariate(1.5))

            for _ in range(n_customers):
                sucursal_id, city, state = self.rng.choice(branches)
                created = at(start - timedelta(days=self.rng.randint(30, 1500)), 10)
                cur.execute(
                    """INSERT INTO clientes (nombre_tienda, nombre_contacto, rfc, telefono, email,
                                             ciudad, estado, sucursal_id, created_at, updated_at)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING cliente_id""",
                    self._new_customer_row(sucursal_id, city, state, created))
                self.customers[cur.fetchone()[0]] = sucursal_id

            inventory_ts = at(start - timedelta(days=1), 21)
            rows = []
            for sucursal_id, _, _ in branches:
                for pid in self.products:
                    qty = self.rng.randint(150, 400)
                    self.stock[(sucursal_id, pid)] = qty
                    rows.append((sucursal_id, pid, qty, inventory_ts, inventory_ts))
            cur.executemany(
                """INSERT INTO inventario (sucursal_id, producto_id, existencia, created_at, updated_at)
                   VALUES (%s, %s, %s, %s, %s)""", rows)

    # ----- one business day -------------------------------------------------
    def simulate_day(self, day: date, apply_changes: bool = True) -> dict[str, int]:
        stats = defaultdict(int)
        with self.conn.cursor() as cur:
            if apply_changes:
                self._price_changes(cur, day, stats)
                self._customer_changes(cur, day, stats)
                self._cancellations(cur, day, stats)
            touched = self._sales(cur, day, stats)
            self._restock(cur, day, touched, stats)
        return dict(stats)

    def _sales(self, cur, day: date, stats) -> set[tuple[int, int]]:
        buy_probability = {6: 0.20}.get(day.weekday(), 0.45)   # Sunday is quiet
        pids = list(self.products)
        weights = [self.products[p].popularity for p in pids]
        folio_seq: dict[int, int] = defaultdict(int)
        touched: set[tuple[int, int]] = set()
        lines = []

        for cliente_id, sucursal_id in self.customers.items():
            if self.rng.random() > buy_probability:
                continue
            ts = at(day, self.rng.randint(7, 18), self.rng.randint(0, 59))
            folio_seq[sucursal_id] += 1
            folio = f"{sucursal_id}-{day:%Y%m%d}-{folio_seq[sucursal_id]:05d}"
            payment = self.rng.choices(*PAYMENT_METHODS)[0]

            chosen = set()
            for pid in self.rng.choices(pids, weights=weights, k=self.rng.randint(3, 12)):
                if pid in chosen:
                    continue
                key = (sucursal_id, pid)
                qty = min(self.rng.choice(CASE_SIZES), self.stock.get(key, 0))
                if qty == 0:            # out of stock: the line is simply lost
                    stats["lost_lines_out_of_stock"] += 1
                    continue
                chosen.add(pid)
                self.stock[key] -= qty
                touched.add(key)
                product = self.products[pid]
                discount = money(product.precio * qty * Decimal("0.05")) if self.rng.random() < 0.1 else money(0)
                lines.append((folio, pid, qty, product.precio, product.costo, discount))
            if not chosen:
                folio_seq[sucursal_id] -= 1
                continue

            cur.execute(
                """INSERT INTO ventas (folio, cliente_id, sucursal_id, fecha_venta, metodo_pago,
                                       created_at, updated_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (folio, cliente_id, sucursal_id, ts, payment, ts, ts))
            stats["ventas"] += 1

        if lines:
            cur.execute("SELECT folio, venta_id, created_at FROM ventas WHERE fecha_venta::date = %s", (day,))
            by_folio = {f: (vid, ts) for f, vid, ts in cur.fetchall()}
            with cur.copy(
                """COPY venta_detalle (venta_id, producto_id, cantidad, precio_unitario,
                                       costo_unitario, descuento, created_at, updated_at) FROM STDIN"""
            ) as copy:
                for folio, pid, qty, price, cost, discount in lines:
                    vid, ts = by_folio[folio]
                    copy.write_row((vid, pid, qty, price, cost, discount, ts, ts))
            stats["venta_detalle"] += len(lines)
        return touched

    def _restock(self, cur, day: date, touched, stats) -> None:
        ts = at(day, 21)
        rows = []
        for key in touched:
            # Most of the time the supplier delivers on time; popular products get bigger orders.
            if self.stock[key] < REORDER_POINT and self.rng.random() < 0.9:
                popularity = self.products[key[1]].popularity
                self.stock[key] += self.rng.randint(200, 400) * max(1, round(popularity))
                stats["restocks"] += 1
            rows.append((self.stock[key], ts, *key))
        cur.executemany(
            """UPDATE inventario SET existencia = %s, updated_at = %s
               WHERE sucursal_id = %s AND producto_id = %s""", rows)
        stats["inventario_updates"] += len(rows)

    def _price_changes(self, cur, day: date, stats) -> None:
        ts = at(day, 6)
        for pid in self.rng.sample(list(self.products), k=self.rng.choice([0, 0, 1, 1, 2, 3])):
            product = self.products[pid]
            factor = self.rng.uniform(1.02, 1.08) if self.rng.random() < 0.8 else self.rng.uniform(0.90, 0.97)
            product.precio = money(float(product.precio) * factor)
            product.costo = money(float(product.costo) * factor)
            cur.execute(
                "UPDATE productos SET precio_venta = %s, costo = %s, updated_at = %s WHERE producto_id = %s",
                (product.precio, product.costo, ts, pid))
            stats["price_changes"] += 1

    def _customer_changes(self, cur, day: date, stats) -> None:
        ts = at(day, 9)
        ids = list(self.customers)
        for cid in self.rng.sample(ids, k=self.rng.choice([0, 0, 1, 2])):
            cur.execute("UPDATE clientes SET telefono = %s, updated_at = %s WHERE cliente_id = %s",
                        (self._phone(), ts, cid))
            stats["customer_updates"] += 1
        if self.rng.random() < 0.03 and len(ids) > 50:
            cid = self.rng.choice(ids)
            cur.execute("UPDATE clientes SET activo = FALSE, updated_at = %s WHERE cliente_id = %s", (ts, cid))
            del self.customers[cid]
            stats["customers_deactivated"] += 1
        if self.rng.random() < 0.10:
            # Pick the branch with our seeded RNG, not PostgreSQL's random(),
            # so the same --seed always produces the same data.
            cur.execute("SELECT sucursal_id, ciudad, estado FROM sucursales ORDER BY sucursal_id")
            sucursal_id, city, state = self.rng.choice(cur.fetchall())
            cur.execute(
                """INSERT INTO clientes (nombre_tienda, nombre_contacto, rfc, telefono, email,
                                         ciudad, estado, sucursal_id, created_at, updated_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING cliente_id""",
                self._new_customer_row(sucursal_id, city, state, ts))
            self.customers[cur.fetchone()[0]] = sucursal_id
            stats["new_customers"] += 1

    def _cancellations(self, cur, day: date, stats) -> None:
        cur.execute(
            """SELECT venta_id FROM ventas
               WHERE estatus = 'COMPLETADA' AND fecha_venta >= %s AND fecha_venta < %s""",
            (day - timedelta(days=3), day))
        recent = [r[0] for r in cur.fetchall()]
        to_cancel = [v for v in recent if self.rng.random() < 0.004]
        ts = at(day, 12)
        for vid in to_cancel:
            cur.execute("UPDATE ventas SET estatus = 'CANCELADA', updated_at = %s WHERE venta_id = %s", (ts, vid))
        stats["cancellations"] += len(to_cancel)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def cmd_seed(args) -> None:
    end = args.end_date or (date.today() - timedelta(days=1))
    start = end - timedelta(days=args.days - 1)
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM ventas")
            if cur.fetchone()[0] and not args.reset:
                sys.exit("The ERP already has data. Use --reset to wipe it and start over.")
            if args.reset:
                cur.execute("""TRUNCATE venta_detalle, ventas, inventario, productos,
                               categorias, clientes, sucursales RESTART IDENTITY CASCADE""")

        sim = ErpSimulator(conn, args.seed)
        sim.create_catalog(start, args.customers)
        conn.commit()
        print(f"Catalog: {len(BRANCHES)} branches, {len(sim.products)} products, {len(sim.customers)} customers")

        day = start
        totals = defaultdict(int)
        while day <= end:
            stats = sim.simulate_day(day, apply_changes=day > start)
            conn.commit()                      # one transaction per business day
            for k, v in stats.items():
                totals[k] += v
            day += timedelta(days=1)
        print(f"History {start} → {end}:")
        for k, v in sorted(totals.items()):
            print(f"  {k:<26}{v:>8}")


def cmd_day(args) -> None:
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT max(fecha_venta)::date FROM ventas")
            last = cur.fetchone()[0]
        if last is None:
            sys.exit("The ERP is empty. Run 'seed' first.")
        day = args.date or (last + timedelta(days=1))
        if day <= last:
            sys.exit(f"{day} is already in the ERP (last business day: {last}).")
        sim = ErpSimulator(conn, args.seed if args.seed is not None else day.toordinal())
        sim.load_state()
        stats = sim.simulate_day(day)
        conn.commit()
    print(f"Business day {day}:")
    for k, v in sorted(stats.items()):
        print(f"  {k:<26}{v:>8}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Abarrotes La Central ERP data generator")
    sub = parser.add_subparsers(dest="command", required=True)

    seed = sub.add_parser("seed", help="Create the catalog and N days of history")
    seed.add_argument("--days", type=int, default=90)
    seed.add_argument("--end-date", type=date.fromisoformat, help="Last day of history (default: yesterday)")
    seed.add_argument("--customers", type=int, default=300)
    seed.add_argument("--seed", type=int, default=42, help="Random seed, for reproducible data")
    seed.add_argument("--reset", action="store_true", help="Wipe existing data first")
    seed.set_defaults(func=cmd_seed)

    day = sub.add_parser("day", help="Simulate the next business day")
    day.add_argument("--date", type=date.fromisoformat, help="Day to simulate (default: the next one)")
    day.add_argument("--seed", type=int, help="Random seed (default: derived from the date)")
    day.set_defaults(func=cmd_day)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
