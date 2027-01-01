import json, os, sqlite3, re
from pathlib import Path
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
import stock
import stock_history
import stock_period
import stock_orders
import stock_stocktake
import stock_checksheet
import excel_export
from upload_limits import (
    LARGE_BODY_MAX_BYTES,
    LARGE_BODY_PATHS,
    OVERSIZE_BODY_ERROR,
    body_limit_for,
)

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / 'static'

WRITE_PATHS = {
    '/api/customers', '/api/suppliers', '/api/products', '/api/locations',
    '/api/customer-products',
    '/api/opening', '/api/opening/correct', '/api/import',
    '/api/legacy-csv/commit',
    '/api/qr-link/commit',
    '/api/qr-link/dismiss',
    '/api/qr-link/dismiss-restore',
    '/api/product-ledger-csv/commit',
    '/api/product-ledger-csv/maker-lookup/adopt',
    '/api/product-ledger-csv/maker-lookup/adopt-bulk',
    '/api/products/merge',
    '/api/products/registry-wipe',
    '/api/opening-stock/wipe',
    '/api/products/display-no/renumber',
    '/api/inbound', '/api/outbound', '/api/inbound/correct',
    '/api/stocktake', '/api/history/correct',
    '/api/stock-close/save',
    '/api/purchase-orders', '/api/purchase-orders/mark-ordered',
    '/api/purchase-orders/cancel', '/api/purchase-orders/receive',
    '/api/purchase-orders/printed',
    '/api/stocktakes/add', '/api/stocktakes/remove', '/api/stocktakes/save', '/api/stocktakes/apply', '/api/stocktakes/order',
    '/api/stocktakes/checksheet/import-preview', '/api/stocktakes/checksheet/import',
    '/api/company-profile',
    '/api/prices/initial', '/api/prices/base', '/api/prices/special', '/api/prices/code-map',
    '/api/customer-products/process-backfill/commit',
}

def _git_short_hash(start):
    """起動時のコードの git コミット（短縮）。git コマンドは使わず .git を直接読む。読めなければ空。"""
    try:
        for d in [start, *start.parents]:
            g = d / '.git'
            if g.is_file():
                line = g.read_text(encoding='utf-8').strip()
                if not line.startswith('gitdir:'):
                    return ''
                g = (d / line[len('gitdir:'):].strip()).resolve()
            elif not g.is_dir():
                continue
            head = (g / 'HEAD').read_text(encoding='utf-8').strip()
            if not head.startswith('ref:'):
                return head[:7]
            ref = head[4:].strip()
            common = g
            if (g / 'commondir').is_file():
                common = (g / (g / 'commondir').read_text(encoding='utf-8').strip()).resolve()
            for base in (g, common):
                f = base / ref
                if f.is_file():
                    return f.read_text(encoding='utf-8').strip()[:7]
            packed = common / 'packed-refs'
            if packed.is_file():
                for row in packed.read_text(encoding='utf-8').splitlines():
                    if row.endswith(' ' + ref):
                        return row.split(' ', 1)[0][:7]
            return ''
    except OSError:
        return ''
    return ''


def _started_label():
    import datetime
    return datetime.datetime.now().strftime('%m/%d %H:%M')


VERSION = {'commit': _git_short_hash(ROOT), 'startedAt': _started_label()}


PO_ID_RE = re.compile(r'^/api/purchase-orders/(\d+)$')
PO_HTML_RE = re.compile(r'^/api/purchase-orders/(\d+)/html$')


def api_get(db_path, mode, path, query, *, can_write=True, actor=None):
    if path == '/api/version':
        return 200, dict(VERSION)
    if path == '/api/import/template':
        import excel_book
        return 200, excel_book.template(include_customers=(mode != 'desk')), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    if path == '/api/qr-link/template':
        import qr_link_import
        return (
            200,
            qr_link_import.template_bytes(),
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            {'Content-Disposition': 'attachment; filename="qr-link-template.xlsx"'},
        )
    if path == '/api/bootstrap':
        with stock.connect(db_path) as c:
            body = stock.bootstrap(c)
        body['mode'] = mode
        body['canWrite'] = bool(can_write)
        body['actorName'] = (actor or {}).get('name') or ''
        body['actorRole'] = (actor or {}).get('role') or ''
        body['isOwner'] = (actor or {}).get('role') == 'owner' or bool((actor or {}).get('manage'))
        import stock_close
        body['stockHold'] = stock_close.hold_state(c)
        body['canHoldStock'] = stock_close.can_hold(actor)
        return 200, body
    if path == '/api/qr-replacement/targets':
        import qr_replacement_targets
        with stock.connect(db_path) as c:
            return 200, qr_replacement_targets.get_targets_detail(c)
    if path == '/api/qr-replacement/export.csv':
        import qr_replacement_targets
        with stock.connect(db_path) as c:
            csv_bytes = qr_replacement_targets.export_csv_bytes(c)
            return (
                200,
                csv_bytes,
                'text/csv; charset=utf-8',
                {'Content-Disposition': 'attachment; filename="qr-replacement-targets.csv"'},
            )
    if path.startswith('/api/prices/'):
        import stock_prices
        q = {k: v[0] for k, v in query.items()}
        try:
            with stock.connect(db_path) as c:
                if path == '/api/prices/review':
                    return 200, stock_prices.review_list(c)
                if path == '/api/prices/product':
                    return 200, stock_prices.product_prices(c, q.get('productId'))
                if path == '/api/prices/code-map':
                    return 200, {'maps': stock_prices.code_maps(c)}
                if path == '/api/prices/lookup':
                    # 納品確認の単価初期値用（特値→基準単価）
                    return 200, stock_prices.lookup(
                        c, customer_id=q.get('customerId'), product_id=q.get('productId'),
                        size_label=q.get('size'), supplier_id=q.get('supplierId'))
        except (ValueError, TypeError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
        return 404, {'error': '見つかりません。'}
    if path == '/api/customer-products/process-backfill/preview':
        import stock_process_backfill
        with stock.connect(db_path) as c:
            return 200, stock_process_backfill.preview(c)
    if path == '/api/products/duplicates':
        import stock_product_merge
        with stock.connect(db_path) as c:
            return 200, stock_product_merge.list_duplicate_groups(c)
    if path == '/api/products/process-service-migration/inventory':
        # 読み取り専用: 部品・資材→加工サービス移行候補の列挙のみ（書込しない）
        import product_ledger_processing_service as proc_svc
        include_leave = (query.get('includeLeave', [''])[0] or '') in ('1', 'true', 'yes')
        with stock.connect(db_path) as c:
            return 200, proc_svc.inventory_process_service_migration(
                c, include_leave=include_leave,
            )
    if path == '/api/opening-stock/wipe/preview':
        import opening_stock_wipe
        try:
            with stock.connect(db_path) as c:
                return 200, opening_stock_wipe.preview_wipe(c, {'_actor': actor or {}, '_canWrite': bool(can_write)})
        except PermissionError as e:
            return 403, {'error': str(e), 'deleted': False}
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '削除内容を確認してください。', 'deleted': False}
    if path == '/api/products/registry-wipe/preview':
        import product_registry_wipe
        try:
            with stock.connect(db_path) as c:
                return 200, product_registry_wipe.preview_wipe(c, {'_actor': actor or {}, '_canWrite': bool(can_write), 'scope': (query.get('scope', [''])[0] or '')})
        except PermissionError as e:
            return 403, {'error': str(e), 'deleted': False}
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '削除内容を確認してください。', 'deleted': False}
    if path == '/api/stock-qr/lookup':
        import stock_qr
        try:
            with closing(stock.connect(db_path)) as c, c:
                return 200, stock_qr.lookup(c, (query.get('qr') or [''])[0])
        except ValueError as e:
            return 400, {'error': str(e) or 'QRを確認してください。', 'qtyChanged': False}
    if path == '/api/stock':
        try:
            with stock.connect(db_path) as c:
                args = {k: v[0] for k, v in query.items()}
                try:
                    lot_limit = int(args.pop('limit')) if 'limit' in args else None
                except ValueError:
                    lot_limit = None
                if (args.get('group') or 'lot') == 'lot':
                    # 在庫明細: 合計は SQL 集計、行は表示する件数だけ組み立てる
                    body = stock.stock_lot_page(c, args, lot_limit=lot_limit)
                elif args.get('group') in stock.GROUPED_STOCK_VIEWS:
                    # 顧客別・商品別・場所別: グループ単位で区切り、表示するグループのロットだけ組み立てる
                    try:
                        offset = int(args.pop('offset', 0) or 0)
                    except ValueError:
                        offset = 0
                    body = stock.stock_group_page(c, args, group_limit=lot_limit, group_offset=offset)
                else:
                    body = stock.slim_stock_view(stock.stock_query(c, args), lot_limit=lot_limit)
        except ValueError as e:
            return 400, {'error': str(e)}
        return 200, body
    if path == '/api/move/targets':
        try:
            with stock.connect(db_path) as c:
                body = stock.move_targets(c, {k: v[0] for k, v in query.items()})
        except ValueError as e:
            return 400, {'error': str(e)}
        return 200, body
    if path == '/api/opening/entries':
        with stock.connect(db_path) as c:
            return 200, stock.opening_entries(c)
    if path == '/api/lots/history':
        lot_id = query.get('lotId', [''])[0]
        if not str(lot_id).isdigit():
            return 400, {'error': '在庫を選んでください。'}
        with stock.connect(db_path) as c:
            return 200, {'events': stock.lot_history(c, int(lot_id))}
    if path == '/api/stock-history':
        try:
            args = {k: v[0] for k, v in query.items()}
            with stock.connect(db_path) as c:
                return 200, stock_history.list_history(c, args)
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
    if path == '/api/stock-close':
        import stock_close
        with stock.connect(db_path) as c:
            return 200, stock_close.list_records(c)
    if path == '/api/stock-close/record':
        import stock_close
        try:
            with stock.connect(db_path) as c:
                return 200, stock_close.record_detail(c, (query.get('id') or [None])[0])
        except ValueError as e:
            return 400, {'error': str(e)}
    if path == '/api/outbound/preview':
        # Allow GET-style preview via query for simple clients; prefer POST.
        try:
            args = {k: v[0] for k, v in query.items()}
            body = {
                'customerProductId': int(args['customerProductId']) if str(args.get('customerProductId', '')).isdigit() else args.get('customerProductId'),
                'size': args.get('size'),
                'locationId': int(args['locationId']) if str(args.get('locationId', '')).isdigit() else args.get('locationId'),
                'qty': int(args['qty']) if str(args.get('qty', '')).isdigit() else args.get('qty'),
            }
            with stock.connect(db_path) as c:
                return 200, stock.plan_outbound(c, body)
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
    if path == '/api/period-summary':
        try:
            args = {k: v[0] for k, v in query.items()}
            with stock.connect(db_path) as c:
                return 200, stock_period.summarize_period(c, args)
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
    if path == '/api/period-summary/history':
        try:
            args = {k: v[0] for k, v in query.items()}
            with stock.connect(db_path) as c:
                return 200, stock_period.period_history(c, args)
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
    if path == '/api/period-summary/export.csv':
        try:
            args = {k: v[0] for k, v in query.items()}
            with stock.connect(db_path) as c:
                data = stock_period.export_csv(c, args)
            return 200, data, 'text/csv; charset=utf-8'
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
    if path == '/api/period-summary/export.xlsx':
        try:
            args = {k: v[0] for k, v in query.items()}
            with stock.connect(db_path) as c:
                data = stock_period.export_xlsx(c, args)
            return 200, data, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
    if path == '/api/registry-export/preview':
        try:
            with stock.connect(db_path) as c:
                return 200, excel_export.preview(c, query)
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
    if path == '/api/registry-export.xlsx':
        try:
            with stock.connect(db_path) as c:
                data, filename = excel_export.export_xlsx(c, query)
            return 200, data, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', {
                'Content-Disposition': excel_export.content_disposition(filename),
            }
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
    if path == '/api/company-profile':
        with stock.connect(db_path) as c:
            return 200, stock_orders.company_profile(c)
    if path == '/api/stocktakes/checksheet.xlsx':
        try:
            with stock.connect(db_path) as c:
                data, filename = stock_checksheet.export_xlsx(c, (query.get('month') or [''])[0])
            return 200, data, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', {
                'Content-Disposition': excel_export.content_disposition(filename),
            }
        except ValueError as e:
            return 400, {'error': str(e)}
    if path in ('/api/stocktakes', '/api/stocktakes/get'):
        try:
            with stock.connect(db_path) as c:
                if path == '/api/stocktakes':
                    return 200, stock_stocktake.list_stocktakes(c)
                return 200, stock_stocktake.get(c, (query.get('month') or [''])[0])
        except ValueError as e:
            return 400, {'error': str(e)}
    if path == '/api/purchase-orders':
        try:
            with stock.connect(db_path) as c:
                return 200, stock_orders.list_purchase_orders(c, {k: v[0] for k, v in query.items()})
        except ValueError as e:
            return 400, {'error': str(e)}
    if path == '/api/purchase-order-products':
        try:
            with stock.connect(db_path) as c:
                return 200, stock_orders.product_candidates(c, {k: v[0] for k, v in query.items()})
        except ValueError as e:
            return 400, {'error': str(e)}
    m = PO_ID_RE.match(path)
    if m:
        try:
            with stock.connect(db_path) as c:
                return 200, stock_orders.get_purchase_order(c, int(m.group(1)))
        except ValueError as e:
            return 400, {'error': str(e)}
    m = PO_HTML_RE.match(path)
    if m:
        try:
            with stock.connect(db_path) as c:
                html = stock_orders.purchase_order_html(c, int(m.group(1)))
            return 200, html.encode('utf-8'), 'text/html; charset=utf-8'
        except ValueError as e:
            return 400, {'error': str(e)}
    return 404, {'error': '見つかりません。'}


def api_post(db_path, mode, path, body, *, can_write=True, actor=None):
    if path in WRITE_PATHS and not can_write:
        return 403, {'error': '閲覧専用のため、数量の変更はできません。'}
    payload = dict(body or {})
    payload['_canWrite'] = bool(can_write)
    if actor:
        payload['_actor'] = actor
    if path.startswith('/api/qr-work/'):
        import qr_work
        return qr_work.dispatch(db_path, path.rsplit('/', 1)[-1], payload)
    if path == '/api/import':
        import excel_book
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                result = excel_book.apply(c, payload)
        except ValueError as e:
            return 400, {'error': str(e) or 'Excelを確認してください。'}
        except sqlite3.IntegrityError:
            return 400, {'error': '同じ内容が既にあるため、読み込みを中止しました。'}
        return 200, result
    if path == '/api/legacy-csv/preview':
        import legacy_csv_import
        try:
            with stock.connect(db_path) as c:
                # プレビューは台帳・在庫を変更しない（読み取りのみ）
                result = legacy_csv_import.build_preview(c, payload)
        except ValueError as e:
            return 400, {'error': str(e) or 'CSVを確認してください。'}
        return 200, result
    if path == '/api/legacy-csv/history':
        import legacy_csv_import
        try:
            with stock.connect(db_path) as c:
                result = legacy_csv_import.file_history(c, payload)
        except ValueError as e:
            return 400, {'error': str(e) or 'CSVを確認してください。'}
        return 200, result
    if path == '/api/legacy-csv/commit':
        import legacy_csv_import
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                result = legacy_csv_import.commit_preview(c, payload, db_path=db_path)
        except stock.StockConflict as e:
            return 409, e.payload
        except stock.BackupError as e:
            cause = getattr(e, 'cause', None)
            print(
                f'legacy-csv commit backup failed: {e}'
                + (f' cause={type(cause).__name__}: {cause}' if cause else ''),
                flush=True,
            )
            return 400, {
                'error': str(e) or stock.BACKUP_FAILED_MESSAGE,
                'code': 'backup_failed',
                'registered': False,
            }
        except ValueError as e:
            return 400, {'error': str(e) or '取込を確認してください。'}
        except sqlite3.IntegrityError:
            return 400, {'error': '同じ内容が既にあるため、取込を中止しました。'}
        except (OSError, sqlite3.Error) as e:
            print(f'legacy-csv commit failed: {type(e).__name__}: {e}', flush=True)
            return 400, {
                'error': '取込を中止しました。登録は完了していません。',
                'code': 'commit_failed',
                'registered': False,
            }
        return 200, result
    if path == '/api/qr-link/preview':
        import qr_link_import
        try:
            with stock.connect(db_path) as c:
                result = qr_link_import.build_preview(c, payload)
        except ValueError as e:
            return 400, {'error': str(e) or 'Excelを確認してください。'}
        return 200, result
    if path == '/api/qr-link/commit':
        import qr_link_import
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                result = qr_link_import.commit_preview(c, payload, db_path=db_path)
        except stock.StockConflict as e:
            return 409, e.payload
        except stock.BackupError as e:
            cause = getattr(e, 'cause', None)
            print(
                f'qr-link commit backup failed: {e}'
                + (f' cause={type(cause).__name__}: {cause}' if cause else ''),
                flush=True,
            )
            return 400, {
                'error': str(e) or stock.BACKUP_FAILED_MESSAGE,
                'code': 'backup_failed',
                'registered': False,
            }
        except ValueError as e:
            return 400, {'error': str(e) or '取込を確認してください。', 'registered': False}
        except sqlite3.IntegrityError:
            return 400, {'error': '同じ旧QRが既にあるため、取込を中止しました。', 'registered': False}
        except (OSError, sqlite3.Error) as e:
            print(f'qr-link commit failed: {type(e).__name__}: {e}', flush=True)
            return 400, {
                'error': '取込を中止しました。登録は完了していません。',
                'code': 'commit_failed',
                'registered': False,
            }
        return 200, result
    if path in ('/api/qr-link/dismiss', '/api/qr-link/dismiss-restore'):
        import qr_link_import
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                if path.endswith('/dismiss-restore'):
                    result = qr_link_import.restore_group(c, payload)
                else:
                    result = qr_link_import.dismiss_group(c, payload)
        except ValueError as e:
            return 400, {'error': str(e) or '対応不要を確認してください。', 'qtyChanged': False}
        return 200, result
    if path == '/api/stock-qr/read':
        import stock_qr
        try:
            with closing(stock.connect(db_path)) as c, c:
                return 200, stock_qr.read_scan(c, payload)
        except ValueError as e:
            return 400, {'error': str(e) or 'QRを確認してください。', 'qtyChanged': False}
        except RuntimeError as e:
            print(f'stock-qr read failed: {e}', flush=True)
            return 400, {'error': '読み取りを中止しました。在庫数量は変えていません。', 'qtyChanged': False}
    if path == '/api/stock-qr':
        import stock_qr
        try:
            with closing(stock.connect(db_path)) as c, c:
                c.execute('BEGIN IMMEDIATE')
                result = stock_qr.show_legacy(c, payload) if payload.get('preferLegacy') else stock_qr.show(c, payload)
        except PermissionError as e:
            return 403, {'error': str(e), 'issued': False, 'qtyChanged': False}
        except ValueError as e:
            return 400, {'error': str(e) or 'QRの対象を確認してください。', 'issued': False, 'qtyChanged': False}
        return 200, result
    if path == '/api/product-ledger-csv/preview':
        import product_ledger_import
        try:
            with stock.connect(db_path) as c:
                result = product_ledger_import.build_preview(c, payload)
        except ValueError as e:
            return 400, {'error': str(e) or 'CSVを確認してください。'}
        return 200, result
    if path == '/api/product-ledger-csv/history':
        import product_ledger_import
        try:
            with stock.connect(db_path) as c:
                result = product_ledger_import.file_history(c, payload)
        except ValueError as e:
            return 400, {'error': str(e) or 'CSVを確認してください。'}
        return 200, result
    if path == '/api/product-ledger-csv/commit':
        import product_ledger_import
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                result = product_ledger_import.commit_preview(c, payload, db_path=db_path)
        except stock.StockConflict as e:
            return 409, e.payload
        except stock.BackupError as e:
            cause = getattr(e, 'cause', None)
            print(
                f'product-ledger commit backup failed: {e}'
                + (f' cause={type(cause).__name__}: {cause}' if cause else ''),
                flush=True,
            )
            return 400, {
                'error': str(e) or stock.BACKUP_FAILED_MESSAGE,
                'code': 'backup_failed',
                'registered': False,
            }
        except ValueError as e:
            print(f'product-ledger commit ValueError: {e}', flush=True)
            return 400, {'error': str(e) or '取込を確認してください。'}
        except RuntimeError as e:
            print(f'product-ledger commit aborted: {type(e).__name__}: {e}', flush=True)
            return 400, {
                'error': str(e) or '取込を中止しました。登録は完了していません。',
                'registered': False,
            }
        except sqlite3.IntegrityError:
            return 400, {'error': '同じ内容が既にあるため、取込を中止しました。'}
        except (OSError, sqlite3.Error) as e:
            print(f'product-ledger commit failed: {type(e).__name__}: {e}', flush=True)
            return 400, {
                'error': '取込を中止しました。登録は完了していません。',
                'code': 'commit_failed',
                'registered': False,
            }
        return 200, result
    if path == '/api/product-ledger-csv/maker-lookup':
        import maker_sku_lookup
        try:
            with stock.connect(db_path) as c:
                result = maker_sku_lookup.search_maker_product(
                    c,
                    manufacturer=payload.get('manufacturer') or '',
                    maker_sku=payload.get('makerSku') or payload.get('maker_sku') or '',
                    current_name=payload.get('currentName') or payload.get('current_name') or '',
                    current_color=payload.get('currentColor') or payload.get('current_color') or '',
                    current_supplement=(
                        payload.get('currentSupplement')
                        or payload.get('current_supplement')
                        or ''
                    ),
                    current_sku=(
                        payload.get('currentSku')
                        or payload.get('current_sku')
                        or payload.get('plannedRegisteredSku')
                        or ''
                    ),
                    source_name=payload.get('sourceName') or payload.get('source_name') or '',
                    supplier=payload.get('supplier') or '',
                )
        except ValueError as e:
            return 400, {'error': str(e) or 'メーカー品番を確認してください。'}
        except (OSError, sqlite3.Error) as e:
            print(f'maker-lookup failed: {type(e).__name__}: {e}', flush=True)
            return 400, {'error': 'メーカー情報の検索に失敗しました。', 'code': 'maker_lookup_failed'}
        return 200, result
    if path == '/api/product-ledger-csv/maker-lookup/from-url':
        import maker_sku_lookup
        try:
            with stock.connect(db_path) as c:
                result = maker_sku_lookup.lookup_maker_product_from_url(
                    c,
                    url=payload.get('url') or payload.get('sourceUrl') or payload.get('source_url') or '',
                    manufacturer=payload.get('manufacturer') or '',
                    maker_sku=payload.get('makerSku') or payload.get('maker_sku') or '',
                    current_name=payload.get('currentName') or payload.get('current_name') or '',
                    current_color=payload.get('currentColor') or payload.get('current_color') or '',
                    current_supplement=(
                        payload.get('currentSupplement')
                        or payload.get('current_supplement')
                        or ''
                    ),
                    current_sku=(
                        payload.get('currentSku')
                        or payload.get('current_sku')
                        or payload.get('plannedRegisteredSku')
                        or ''
                    ),
                    source_name=payload.get('sourceName') or payload.get('source_name') or '',
                    supplier=payload.get('supplier') or '',
                )
        except ValueError as e:
            return 400, {'error': str(e) or 'URLとメーカー品番を確認してください。'}
        except (OSError, sqlite3.Error) as e:
            print(f'maker-lookup from-url failed: {type(e).__name__}: {e}', flush=True)
            return 400, {
                'error': '指定URLからの商品情報取得に失敗しました。',
                'code': 'maker_lookup_from_url_failed',
            }
        return 200, result
    if path == '/api/product-ledger-csv/maker-lookup/adopt-bulk':
        import maker_sku_lookup
        items = payload.get('items') or []
        results = []
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                for item in items:
                    res = maker_sku_lookup.adopt_maker_correction(
                        c,
                        manufacturer=item.get('manufacturer') or '',
                        maker_sku=item.get('makerSku') or item.get('maker_sku') or '',
                        name=item.get('name') or '',
                        color=item.get('color') or '',
                        supplement=item.get('supplement') or '',
                        position=item.get('position') or '',
                        planned_registered_sku=(
                            item.get('plannedRegisteredSku')
                            or item.get('planned_registered_sku')
                            or ''
                        ),
                        source_url=item.get('sourceUrl') or item.get('source_url') or '',
                        source_sku=item.get('sourceSku') or item.get('source_sku') or '',
                        usage_note=item.get('usageNote') or item.get('usage_note') or '',
                        original_title=(
                            item.get('originalTitle')
                            or item.get('original_title')
                            or ''
                        ),
                        maker_color_code=(
                            item.get('makerColorCode')
                            or item.get('maker_color_code')
                            or ''
                        ),
                        base_sku_override=(
                            item.get('baseSku')
                            or item.get('base_sku')
                            or ''
                        ),
                        current_color=(
                            item.get('currentColor')
                            or item.get('current_color')
                            or ''
                        ),
                    )
                    results.append(res)
                c.commit()
            return 200, {'results': results, 'count': len(results)}
        except ValueError as e:
            return 400, {'error': str(e) or '採用内容を確認してください。'}

    if path == '/api/product-ledger-csv/maker-lookup/adopt':
        import maker_sku_lookup
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                result = maker_sku_lookup.adopt_maker_correction(
                    c,
                    manufacturer=payload.get('manufacturer') or '',
                    maker_sku=payload.get('makerSku') or payload.get('maker_sku') or '',
                    name=payload.get('name') or '',
                    color=payload.get('color') or '',
                    supplement=payload.get('supplement') or '',
                    position=payload.get('position') or '',
                    planned_registered_sku=(
                        payload.get('plannedRegisteredSku')
                        or payload.get('planned_registered_sku')
                        or ''
                    ),
                    source_url=payload.get('sourceUrl') or payload.get('source_url') or '',
                    source_sku=payload.get('sourceSku') or payload.get('source_sku') or '',
                    usage_note=payload.get('usageNote') or payload.get('usage_note') or '',
                    original_title=(
                        payload.get('originalTitle')
                        or payload.get('original_title')
                        or ''
                    ),
                    maker_color_code=(
                        payload.get('makerColorCode')
                        or payload.get('maker_color_code')
                        or ''
                    ),
                    base_sku_override=(
                        payload.get('baseSku')
                        or payload.get('base_sku')
                        or ''
                    ),
                    current_color=(
                        payload.get('currentColor')
                        or payload.get('current_color')
                        or ''
                    ),
                )
                c.commit()
        except ValueError as e:
            return 400, {'error': str(e) or '採用内容を確認してください。'}
        except (OSError, sqlite3.Error) as e:
            print(f'maker-lookup adopt failed: {type(e).__name__}: {e}', flush=True)
            return 400, {'error': '採用内容の保存に失敗しました。', 'code': 'maker_adopt_failed'}
        return 200, result
    if path == '/api/product-ledger-csv/maker-lookup/bulk/plan':
        import maker_sku_bulk_lookup
        try:
            result = maker_sku_bulk_lookup.classify_incremental_bulk_selection(
                selected_codes=payload.get('selectedCodes') or payload.get('selected_codes') or [],
                sku_groups=payload.get('skuGroups') or payload.get('sku_groups') or [],
                rows=payload.get('rows') or [],
                prior_results=payload.get('priorResults') or payload.get('prior_results') or [],
                force_search_keys=(
                    payload.get('forceSearchKeys') or payload.get('force_search_keys') or []
                ),
            )
        except ValueError as e:
            return 400, {'error': str(e) or '一括取得の事前確認に失敗しました。'}
        except (OSError, sqlite3.Error, TypeError) as e:
            print(f'maker-lookup bulk plan failed: {type(e).__name__}: {e}', flush=True)
            return 400, {'error': '一括取得の事前確認に失敗しました。', 'code': 'maker_bulk_plan_failed'}
        return 200, result
    if path == '/api/product-ledger-csv/maker-lookup/bulk/start':
        import maker_sku_bulk_lookup
        try:
            result = maker_sku_bulk_lookup.start_bulk_lookup_job(
                db_path,
                selected_codes=payload.get('selectedCodes') or payload.get('selected_codes') or [],
                sku_groups=payload.get('skuGroups') or payload.get('sku_groups') or [],
                rows=payload.get('rows') or [],
                max_targets=payload.get('maxTargets') or payload.get('max_targets') or None,
            )
        except ValueError as e:
            return 400, {'error': str(e) or '一括取得を開始できません。'}
        except (OSError, sqlite3.Error, TypeError) as e:
            print(f'maker-lookup bulk start failed: {type(e).__name__}: {e}', flush=True)
            return 400, {'error': '一括取得の開始に失敗しました。', 'code': 'maker_bulk_start_failed'}
        return 200, result
    if path == '/api/product-ledger-csv/maker-lookup/bulk/status':
        import maker_sku_bulk_lookup
        try:
            result = maker_sku_bulk_lookup.get_bulk_lookup_job(
                payload.get('jobId') or payload.get('job_id') or '',
            )
        except ValueError as e:
            return 400, {'error': str(e) or '一括取得ジョブが見つかりません。'}
        return 200, result
    if path == '/api/product-ledger-csv/maker-lookup/bulk/cancel':
        import maker_sku_bulk_lookup
        try:
            result = maker_sku_bulk_lookup.cancel_bulk_lookup_job(
                payload.get('jobId') or payload.get('job_id') or '',
            )
        except ValueError as e:
            return 400, {'error': str(e) or '一括取得ジョブが見つかりません。'}
        return 200, result
    if path == '/api/products/merge/preview':
        import stock_product_merge
        try:
            with stock.connect(db_path) as c:
                return 200, stock_product_merge.preview_merge(c, payload)
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '統合内容を確認してください。'}
    if path == '/api/products/merge':
        import stock_product_merge
        if not can_write:
            return 403, {'error': '閲覧専用のため、商品の統合はできません。'}
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                result = stock_product_merge.execute_merge(c, payload, db_path=db_path)
        except stock.StockConflict as e:
            return 409, e.payload
        except stock.BackupError as e:
            cause = getattr(e, 'cause', None)
            print(
                f'product merge backup failed: {e}'
                + (f' cause={type(cause).__name__}: {cause}' if cause else ''),
                flush=True,
            )
            return 400, {
                'error': str(e) or stock.BACKUP_FAILED_MESSAGE,
                'code': 'backup_failed',
                'registered': False,
            }
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '統合を確認してください。'}
        except sqlite3.IntegrityError:
            return 400, {'error': '同じ統合操作が既にあるため、中止しました。'}
        except (OSError, sqlite3.Error) as e:
            print(f'product merge failed: {type(e).__name__}: {e}', flush=True)
            return 400, {
                'error': '統合を中止しました。変更は完了していません。',
                'code': 'commit_failed',
                'registered': False,
            }
        return 200, result
    if path == '/api/products/display-no/renumber':
        if not can_write:
            return 403, {'error': '閲覧専用のため実行できません。'}
        role = stock.text(((payload or {}).get('_actor') or {}).get('role') if isinstance((payload or {}).get('_actor'), dict) else '')
        if role != 'owner':
            return 403, {'error': '主管理者だけが実行できます。'}
        with stock.connect(db_path) as c:
            c.execute('BEGIN IMMEDIATE')
            counts = stock.renumber_display_no(c, (payload or {}).get('order') or [])
        return 200, {'ok': True, 'counts': counts}
    if path == '/api/opening-stock/wipe':
        import opening_stock_wipe
        if not can_write:
            return 403, {'error': '閲覧専用のため、初期在庫の全削除はできません。', 'deleted': False}
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                result = opening_stock_wipe.execute_wipe(c, payload, db_path=db_path)
        except PermissionError as e:
            return 403, {'error': str(e), 'deleted': False}
        except opening_stock_wipe.OpeningWipeBlocked as e:
            return 409, e.payload
        except stock.BackupError as e:
            return 400, {
                'error': '削除前のバックアップに失敗したため、削除を中止しました。初期在庫は変わっていません。',
                'code': 'backup_failed',
                'deleted': False,
            }
        except ValueError as e:
            return 400, {'error': str(e) or '削除内容を確認してください。', 'deleted': False}
        except (RuntimeError, sqlite3.IntegrityError, OSError, sqlite3.Error) as e:
            print(f'opening stock wipe failed: {type(e).__name__}: {e}', flush=True)
            return 400, {
                'error': '初期在庫の全削除を中止しました。変更は完了していません。',
                'code': 'wipe_failed',
                'deleted': False,
            }
        return 200, result
    if path == '/api/products/registry-wipe':
        import product_registry_wipe
        if not can_write:
            return 403, {'error': '閲覧専用のため、商品登録の全削除はできません。', 'deleted': False}
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                result = product_registry_wipe.execute_wipe(c, payload, db_path=db_path)
        except PermissionError as e:
            return 403, {'error': str(e), 'deleted': False}
        except product_registry_wipe.RegistryWipeBlocked as e:
            return 409, e.payload
        except stock.BackupError as e:
            cause = getattr(e, 'cause', None)
            print(
                f'product registry wipe backup failed: {e}'
                + (f' cause={type(cause).__name__}: {cause}' if cause else ''),
                flush=True,
            )
            return 400, {
                'error': '削除前のバックアップに失敗したため、削除を中止しました。商品登録は変わっていません。',
                'code': 'backup_failed',
                'deleted': False,
            }
        except ValueError as e:
            return 400, {'error': str(e) or '削除内容を確認してください。', 'deleted': False}
        except (RuntimeError, sqlite3.IntegrityError, OSError, sqlite3.Error) as e:
            print(f'product registry wipe failed: {type(e).__name__}: {e}', flush=True)
            return 400, {
                'error': '商品登録の全削除を中止しました。変更は完了していません。',
                'code': 'commit_failed',
                'deleted': False,
            }
        return 200, result
    if path in ('/api/stock-close/hold', '/api/stock-close/release', '/api/stock-close/save'):
        import stock_close
        if path != '/api/stock-close/save' and not stock_close.can_hold(payload.get('_actor')):
            return 403, {
                'error': '在庫更新の停止と解除は、倉庫担当と主管理者だけが実行できます。',
                'code': 'hold_forbidden',
            }
        try:
            with stock.connect(db_path) as c:
                c.execute('BEGIN IMMEDIATE')
                if path == '/api/stock-close/save':
                    result = stock_close.save_record(c, payload)
                elif path == '/api/stock-close/hold':
                    result = stock_close.set_hold(c, payload, held=True)
                else:
                    result = stock_close.set_hold(c, payload, held=False)
        except PermissionError as e:
            return 403, {'error': str(e), 'code': 'hold_forbidden'}
        except ValueError as e:
            return 400, {'error': str(e) or '確認してください。', 'registered': False}
        return 200, result
    if path == '/api/outbound/preview':
        try:
            with stock.connect(db_path) as c:
                return 200, stock.plan_outbound(c, payload)
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
    if path == '/api/purchase-orders/preview':
        # Pre-save PDF/print preview (HTML). Does not persist or change status.
        try:
            with stock.connect(db_path) as c:
                html = stock_orders.preview_purchase_order_html(c, payload)
            return 200, html.encode('utf-8'), 'text/html; charset=utf-8'
        except (ValueError, TypeError, KeyError) as e:
            return 400, {'error': str(e) or '入力を確認してください。'}
    import stock_prices
    import stock_process_backfill
    routes = {
        '/api/prices/initial': stock_prices.run_initial,
        '/api/prices/base': stock_prices.save_base,
        '/api/prices/special': stock_prices.save_special,
        '/api/prices/code-map': stock_prices.save_code_map,
        '/api/customer-products/process-backfill/commit': stock_process_backfill.commit,
        '/api/customers': stock.save_customer,
        '/api/customers/unify-preview': stock.preview_customer_duplicates,
        '/api/customers/unify-apply': stock.apply_customer_duplicates_merge,
        '/api/suppliers': stock.save_supplier,
        '/api/suppliers/unify-preview': stock.preview_supplier_duplicates,
        '/api/suppliers/unify-apply': stock.apply_supplier_duplicates_merge,
        '/api/products': stock.save_product,
        '/api/customer-products': stock.ensure_customer_product,
        '/api/locations': stock.save_location,
        '/api/opening': stock.register_opening,
        '/api/opening/correct': stock.correct_opening,
        '/api/inbound': stock.register_inbound,
        '/api/outbound': stock.register_outbound,
        '/api/inbound/correct': stock.correct_inbound,
        '/api/stocktake': stock.register_stocktake,
        '/api/history/correct': stock.correct_history_move,
        '/api/purchase-orders': stock_orders.save_purchase_order,
        '/api/purchase-orders/mark-ordered': stock_orders.mark_ordered,
        '/api/purchase-orders/cancel': stock_orders.cancel_purchase_order,
        '/api/purchase-orders/receive': stock_orders.receive_purchase_order,
        '/api/purchase-orders/printed': stock_orders.mark_printed,
        '/api/stocktakes/add': stock_stocktake.add_customer,
        '/api/stocktakes/remove': stock_stocktake.remove_customer,
        '/api/stocktakes/save': stock_stocktake.save,
        '/api/stocktakes/order': stock_stocktake.save_order,
        '/api/stocktakes/apply': stock_stocktake.apply,
        '/api/stocktakes/checksheet/import-preview': stock_checksheet.import_preview,
        '/api/stocktakes/checksheet/import': stock_checksheet.import_apply,
        '/api/company-profile': stock_orders.save_company_profile,
    }
    fn = routes.get(path)
    if not fn:
        return 404, {'error': '見つかりません。'}
    try:
        with stock.connect(db_path) as c:
            c.execute('BEGIN IMMEDIATE')
            result = fn(c, payload)
    except stock.StockConflict as e:
        return 409, e.payload
    except (ValueError, TypeError, KeyError) as e:
        return 400, {'error': str(e) or '入力を確認してください。'}
    except sqlite3.IntegrityError:
        if path in ('/api/opening', '/api/inbound', '/api/outbound', '/api/stocktake'):
            with stock.connect(db_path) as c:
                if path == '/api/opening':
                    row = c.execute('SELECT id FROM opening_batches WHERE client_token=?', (stock.text(payload.get('token')),)).fetchone()
                    if row:
                        return 200, stock.batch_result(c, row['id'], True)
                else:
                    row = c.execute('SELECT id FROM move_batches WHERE client_token=?', (stock.text(payload.get('token')),)).fetchone()
                    if row:
                        return 200, stock._move_token_result(c, row['id'], True)
        if path in ('/api/purchase-orders', '/api/purchase-orders/receive'):
            with stock.connect(db_path) as c:
                if path == '/api/purchase-orders':
                    row = c.execute(
                        'SELECT id FROM purchase_orders WHERE client_token=?',
                        (stock.text(payload.get('token')),),
                    ).fetchone()
                    if row:
                        return 200, {**stock_orders.get_purchase_order(c, row['id']), 'already': True}
                else:
                    row = c.execute(
                        'SELECT purchase_order_id FROM purchase_order_receipts WHERE client_token=?',
                        (stock.text(payload.get('token')),),
                    ).fetchone()
                    if row:
                        return 200, {
                            **stock_orders.get_purchase_order(c, row['purchase_order_id']),
                            'already': True,
                        }
        return 400, {'error': '同じ内容が既にあるため、保存しませんでした。'}
    return 200, result


def make_handler(db_path, mode):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            print(f'{self.address_string()} {fmt % args}', flush=True)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path.startswith('/api/'):
                result = api_get(db_path, mode, parsed.path, parse_qs(parsed.query), can_write=True)
                if len(result) >= 3:
                    headers = result[3] if len(result) > 3 else None
                    self.send_bytes(result[0], result[1], result[2], headers)
                else:
                    self.send(result[0], result[1])
                return
            if parsed.path == '/fonts.css' or parsed.path.startswith('/fonts/'):
                desk_root = ROOT.parent
                if parsed.path == '/fonts.css':
                    path = (desk_root / 'fonts.css').resolve()
                    kind = 'text/css; charset=utf-8'
                    cache = 'no-store'
                    if 'v=' in (parsed.query or ''):
                        cache = 'public, max-age=31536000, immutable'
                else:
                    rel = parsed.path[len('/fonts/'):]
                    if not rel or '/' in rel or rel in ('.', '..') or '..' in rel:
                        self.send(404, {'error': '見つかりません。'})
                        return
                    font_root = (desk_root / 'fonts').resolve()
                    path = (font_root / rel).resolve()
                    if font_root not in path.parents and path != font_root:
                        self.send(404, {'error': '見つかりません。'})
                        return
                    kinds = {'.woff2': 'font/woff2', '.txt': 'text/plain; charset=utf-8'}
                    kind = kinds.get(path.suffix.lower())
                    if not kind:
                        self.send(404, {'error': '見つかりません。'})
                        return
                    cache = 'public, max-age=31536000, immutable' if path.suffix.lower() == '.woff2' else 'no-store'
                if not path.is_file():
                    self.send(404, {'error': '見つかりません。'})
                    return
                data = path.read_bytes()
                self.send_response(200)
                self.send_header('Content-Type', kind)
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', cache)
                self.end_headers()
                self.wfile.write(data)
                return
            name = 'index.html' if parsed.path == '/' else parsed.path.lstrip('/')
            path = (STATIC / name).resolve()
            if STATIC.resolve() not in path.parents and path != STATIC.resolve():
                self.send(404, {'error': '見つかりません。'})
                return
            if not path.is_file():
                self.send(404, {'error': '見つかりません。'})
                return
            kind = 'text/html; charset=utf-8' if path.suffix == '.html' else 'text/css; charset=utf-8' if path.suffix == '.css' else 'text/javascript; charset=utf-8'
            data = path.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if not self.headers.get('X-Stock-Request') == '1':
                self.send(400, {'error': '画面からの操作だけを受け付けます。'})
                return
            host = (self.headers.get('Origin') or '').replace('http://', '').split(':')[0]
            if host not in ('127.0.0.1', 'localhost'):
                self.send(400, {'error': 'このパソコンからの操作だけを受け付けます。'})
                return
            length = int(self.headers.get('Content-Length') or 0)
            path = urlparse(self.path).path
            if length > body_limit_for(path):
                self.send(400, {'error': OVERSIZE_BODY_ERROR})
                return
            try:
                body = json.loads(self.rfile.read(length).decode('utf-8') or '{}')
            except json.JSONDecodeError:
                self.send(400, {'error': '送信内容を読めませんでした。'})
                return
            try:
                result = api_post(db_path, mode, urlparse(self.path).path, body, can_write=True)
            except Exception as e:
                # Never tear the HTTP response (browser would only show Failed to fetch).
                print(f'api_post crashed path={path}: {type(e).__name__}: {e}', flush=True)
                self.send(500, {
                    'error': '処理中にエラーが発生しました。登録は完了していません。',
                    'registered': False,
                })
                return
            if len(result) >= 3:
                headers = result[3] if len(result) > 3 else None
                self.send_bytes(result[0], result[1], result[2], headers)
            else:
                self.send(result[0], result[1])

        def send(self, status, body):
            self.send_bytes(status, json.dumps(body, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

        def send_bytes(self, status, data, kind, headers=None):
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)
    return Handler


def prepare(db_path, mode):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    path = Path(db_path)
    if path.is_file():
        with stock.connect(db_path) as c:
            if stock.needs_migration(c):
                stock.backup_sqlite(path)
    with stock.connect(db_path) as c:
        stock.initialize(c)
        if mode == 'sample' and not c.execute("SELECT 1 FROM settings WHERE key='seeded'").fetchone():
            import sample_data
            sample_data.seed(c)
            c.execute("INSERT INTO settings VALUES('seeded','1')")
