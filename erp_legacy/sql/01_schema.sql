-- =====================================================================
-- Abarrotes La Central · Legacy ERP schema (simulated)
-- Table and column names are in Spanish, as in the real legacy system.
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS erp;
SET search_path TO erp;

-- ---------------------------------------------------------------------
-- updated_at trigger
-- Every table carries created_at / updated_at. Incremental extraction
-- (DATA-004) depends on updated_at, so it must change on EVERY update.
-- If the caller sets updated_at explicitly (the data generator does, to
-- simulate past dates), that value is kept; otherwise it becomes now().
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    IF NEW.updated_at IS NOT DISTINCT FROM OLD.updated_at THEN
        NEW.updated_at := now();
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------
-- Branches
-- ---------------------------------------------------------------------
CREATE TABLE sucursales (
    sucursal_id     SERIAL PRIMARY KEY,
    nombre          VARCHAR(100) NOT NULL,
    ciudad          VARCHAR(100) NOT NULL,
    estado          VARCHAR(100) NOT NULL,
    fecha_apertura  DATE NOT NULL,
    created_at      TIMESTAMP NOT NULL DEFAULT now(),
    updated_at      TIMESTAMP NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Customers (neighborhood grocery stores). Contains PII: rfc, telefono, email.
-- ---------------------------------------------------------------------
CREATE TABLE clientes (
    cliente_id       SERIAL PRIMARY KEY,
    nombre_tienda    VARCHAR(150) NOT NULL,
    nombre_contacto  VARCHAR(150) NOT NULL,
    rfc              VARCHAR(13)  NOT NULL,
    telefono         VARCHAR(20),
    email            VARCHAR(150),
    ciudad           VARCHAR(100) NOT NULL,
    estado           VARCHAR(100) NOT NULL,
    sucursal_id      INT NOT NULL REFERENCES sucursales (sucursal_id),
    activo           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMP NOT NULL DEFAULT now(),
    updated_at       TIMESTAMP NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Product categories
-- ---------------------------------------------------------------------
CREATE TABLE categorias (
    categoria_id  SERIAL PRIMARY KEY,
    nombre        VARCHAR(100) NOT NULL UNIQUE,
    created_at    TIMESTAMP NOT NULL DEFAULT now(),
    updated_at    TIMESTAMP NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Products. precio_venta and costo are OVERWRITTEN when they change:
-- the ERP keeps no price history (requirement R7 is solved in DATA-010).
-- ---------------------------------------------------------------------
CREATE TABLE productos (
    producto_id   SERIAL PRIMARY KEY,
    sku           VARCHAR(20)  NOT NULL UNIQUE,
    nombre        VARCHAR(150) NOT NULL,
    marca         VARCHAR(100) NOT NULL,
    categoria_id  INT NOT NULL REFERENCES categorias (categoria_id),
    unidad        VARCHAR(20)  NOT NULL,
    precio_venta  NUMERIC(10, 2) NOT NULL CHECK (precio_venta > 0),
    costo         NUMERIC(10, 2) NOT NULL CHECK (costo > 0),
    activo        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMP NOT NULL DEFAULT now(),
    updated_at    TIMESTAMP NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Sales header. A cancellation UPDATES estatus (it is not a delete),
-- so incremental extraction picks it up through updated_at.
-- ---------------------------------------------------------------------
CREATE TABLE ventas (
    venta_id     BIGSERIAL PRIMARY KEY,
    folio        VARCHAR(20) NOT NULL UNIQUE,
    cliente_id   INT NOT NULL REFERENCES clientes (cliente_id),
    sucursal_id  INT NOT NULL REFERENCES sucursales (sucursal_id),
    fecha_venta  TIMESTAMP NOT NULL,
    metodo_pago  VARCHAR(20) NOT NULL CHECK (metodo_pago IN ('EFECTIVO', 'TRANSFERENCIA', 'CREDITO')),
    estatus      VARCHAR(20) NOT NULL DEFAULT 'COMPLETADA' CHECK (estatus IN ('COMPLETADA', 'CANCELADA')),
    created_at   TIMESTAMP NOT NULL DEFAULT now(),
    updated_at   TIMESTAMP NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Sales lines. Price and cost are copied at the moment of sale.
-- ---------------------------------------------------------------------
CREATE TABLE venta_detalle (
    venta_detalle_id  BIGSERIAL PRIMARY KEY,
    venta_id          BIGINT NOT NULL REFERENCES ventas (venta_id),
    producto_id       INT NOT NULL REFERENCES productos (producto_id),
    cantidad          INT NOT NULL CHECK (cantidad > 0),
    precio_unitario   NUMERIC(10, 2) NOT NULL,
    costo_unitario    NUMERIC(10, 2) NOT NULL,
    descuento         NUMERIC(10, 2) NOT NULL DEFAULT 0,
    created_at        TIMESTAMP NOT NULL DEFAULT now(),
    updated_at        TIMESTAMP NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Inventory: current stock per branch and product (no movement history).
-- ---------------------------------------------------------------------
CREATE TABLE inventario (
    sucursal_id  INT NOT NULL REFERENCES sucursales (sucursal_id),
    producto_id  INT NOT NULL REFERENCES productos (producto_id),
    existencia   INT NOT NULL CHECK (existencia >= 0),
    created_at   TIMESTAMP NOT NULL DEFAULT now(),
    updated_at   TIMESTAMP NOT NULL DEFAULT now(),
    PRIMARY KEY (sucursal_id, producto_id)
);

-- ---------------------------------------------------------------------
-- Triggers and indexes for incremental extraction
-- ---------------------------------------------------------------------
DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['sucursales','clientes','categorias','productos',
                             'ventas','venta_detalle','inventario']
    LOOP
        EXECUTE format('CREATE TRIGGER trg_%1$s_updated_at BEFORE UPDATE ON erp.%1$I
                        FOR EACH ROW EXECUTE FUNCTION erp.set_updated_at()', t);
        EXECUTE format('CREATE INDEX idx_%1$s_updated_at ON erp.%1$I (updated_at)', t);
    END LOOP;
END $$;

CREATE INDEX idx_ventas_fecha_venta ON ventas (fecha_venta);
CREATE INDEX idx_venta_detalle_venta ON venta_detalle (venta_id);
