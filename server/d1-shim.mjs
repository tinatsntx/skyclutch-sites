// Local-only subset of the Cloudflare D1 API.  Keep application code limited
// to prepare().bind().first()/all()/run() and batch() so this can be swapped
// for the Sites binding without adapters.
import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';

const schema = readFileSync(new URL('./schema.sql', import.meta.url), 'utf8');

function asRow(row) {
  return row == null ? null : Object.assign({}, row);
}

function meta(result = {}) {
  const lastRowId = result.lastInsertRowid;
  return {
    changes: Number(result.changes || 0),
    last_row_id: typeof lastRowId === 'bigint' ? Number(lastRowId) : lastRowId ?? 0,
  };
}

function d1Result(result) {
  return { success: true, meta: meta(result) };
}

function isReadSql(sql) {
  return /^\s*(?:SELECT|WITH|EXPLAIN|PRAGMA\b)/i.test(sql);
}

class D1PreparedStatement {
  constructor(database, sql, values = []) {
    this.database = database;
    this.sql = sql;
    this.values = values;
  }

  bind(...values) {
    return new D1PreparedStatement(this.database, this.sql, values);
  }

  async first(columnName) {
    const row = this.database._native.prepare(this.sql).get(...this.values);
    const value = asRow(row);
    return columnName && value ? value[columnName] : value;
  }

  async all() {
    const statement = this.database._native.prepare(this.sql);
    const results = statement.all(...this.values).map(asRow);
    return { results, success: true, meta: {} };
  }

  async run() {
    return this._execute();
  }

  _execute() {
    const statement = this.database._native.prepare(this.sql);
    if (isReadSql(this.sql)) {
      return { results: statement.all(...this.values).map(asRow), success: true, meta: {} };
    }
    return d1Result(statement.run(...this.values));
  }
}

export class D1Database {
  constructor(path = ':memory:') {
    this._native = new DatabaseSync(path);
    // Upgrade the previous local event table before applying the idempotent schema.
    const columns = this._native.prepare('PRAGMA table_info(events)').all();
    if (columns.length && !columns.some(column => column.name === 'event_id')) {
      const migration = readFileSync(new URL('./migrations/001-public-hardening.sql', import.meta.url), 'utf8');
      this._native.exec('BEGIN IMMEDIATE');
      try {
        this._native.exec(migration);
        this._native.exec('COMMIT');
      } catch (error) {
        this._native.exec('ROLLBACK');
        throw error;
      }
    }
    this._native.exec(schema);
  }

  prepare(sql) {
    if (typeof sql !== 'string' || !sql.trim()) throw new TypeError('SQL must be a non-empty string');
    return new D1PreparedStatement(this, sql);
  }

  async batch(statements) {
    if (!Array.isArray(statements)) throw new TypeError('batch expects an array');
    for (const statement of statements) {
      if (!(statement instanceof D1PreparedStatement) || statement.database !== this) {
        throw new TypeError('batch statements must be prepared by this database');
      }
    }
    this._native.exec('BEGIN IMMEDIATE');
    try {
      const results = statements.map((statement) => statement._execute());
      this._native.exec('COMMIT');
      return results;
    } catch (error) {
      try { this._native.exec('ROLLBACK'); } catch { /* transaction was already closed */ }
      throw error;
    }
  }

  close() {
    this._native.close();
  }
}

export function createDB(path = ':memory:') {
  return new D1Database(path);
}
