import React, { useEffect, useId, useRef, useState } from 'react';
import { Search } from 'lucide-react';
import { message as copyText, phrase } from '../preferences/messages.js';
import { FeeCalculationDetails } from './FeeCalculationDetails';
import { Badge, Field, State, money, usePortalData } from './PortalPanels';
import './FinanceRecordLookup.css';

function InvoiceCalculation({ client, id }) {
  const [state, setState] = useState({ loading: true });
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setState({ loading: true });
    client.getBillingInvoice(id, { signal })
      .then(invoice => { if (!signal.aborted) setState({ invoice }); })
      .catch(error => { if (!signal.aborted) setState({ error }); });
    return () => controller.abort();
  }, [client, id, revision]);
  return <>
    <State state={{ ...state, refresh: () => setRevision(value => value + 1) }} />
    {state.invoice?.items.length > 0 && <ul className="finance-invoice-lines">{state.invoice.items.map(item => <li key={item.id}>
      <strong>{copyText(item.description)} · {money(item.amount_vnd)}</strong>
      <FeeCalculationDetails calculation={item.calculation_snapshot} />
    </li>)}</ul>}
    {state.invoice?.items.length === 0 && <p>{copyText('Hóa đơn chưa có dòng tính phí để hiển thị.')}</p>}
  </>;
}

function InvoiceResult({ client, invoice, initialOpen, onStartDebtReduction }) {
  const [open, setOpen] = useState(Boolean(initialOpen));
  const eligible = ['ISSUED', 'PARTIALLY_PAID'].includes(invoice.status) && invoice.outstanding_vnd > 0;
  return <article className="finance-lookup-result">
    <div className="finance-lookup-result-heading"><h3>{invoice.invoice_number}</h3><Badge status={invoice.status} /></div>
    <p>{phrase('Căn {0} · {1} ({2}) · Kỳ {3}', invoice.unit_number, invoice.building_name, invoice.building_code, invoice.period_key)}</p>
    <dl className="finance-lookup-amounts">
      <div><dt>{copyText('Tổng tiền')}</dt><dd>{money(invoice.total_vnd)}</dd></div>
      <div><dt>{copyText('Còn phải thu')}</dt><dd>{money(invoice.outstanding_vnd)}</dd></div>
    </dl>
    {eligible && onStartDebtReduction && <div><button className="button-secondary" type="button"
      onClick={() => onStartDebtReduction(invoice.id)}>{copyText('Đề nghị giảm công nợ')}</button></div>}
    <details open={open} onToggle={event => setOpen(event.currentTarget.open)}>
      <summary>{copyText('Chi tiết hóa đơn')}</summary>
      {open && <InvoiceCalculation client={client} id={invoice.id} />}
    </details>
  </article>;
}

export function FinanceRecordLookup({ client, initialInvoiceId, onStartDebtReduction, onOpenReceipt }) {
  const [input, setInput] = useState('');
  const [search, setSearch] = useState(() => initialInvoiceId ? { invoice_id: initialInvoiceId, page: 1 } : null);
  const query = usePortalData(client, '/finance/records-lookup', search || {}, Boolean(search));
  const headingId = useId();
  const heading = useRef(null);
  useEffect(() => {
    if (initialInvoiceId) {
      heading.current?.focus({ preventScroll: true });
      heading.current?.scrollIntoView({ block: 'start' });
    }
  }, [initialInvoiceId]);

  function submit(event) {
    event.preventDefault();
    const code = input.trim().toUpperCase();
    if (!code) return;
    if (search?.code === code && search.page === 1) query.refresh();
    else setSearch({ code, page: 1 });
  }

  const invoices = query.data?.invoices || [];
  const receipts = query.data?.receipts || [];
  return <section className="surface finance-lookup" aria-labelledby={headingId}>
    <h2 id={headingId} ref={heading} tabIndex={-1}>{copyText('Tra cứu hóa đơn và biên lai')}</h2>
    <form role="search" aria-label={copyText('Tra cứu trong tài chính')} className="finance-lookup-form" onSubmit={submit}>
      <Field label="Số hóa đơn, số biên lai, mã căn hộ hoặc mã tài khoản phí">
        <input type="search" autoComplete="off" maxLength={120} value={input} onChange={event => {
          setInput(event.target.value);
          if (!event.target.value.trim()) setSearch(null);
        }} />
      </Field>
      <button type="submit" className="button-primary" disabled={!input.trim()}>
        <Search size={16} aria-hidden="true" />{copyText('Tra cứu')}
      </button>
    </form>
    <State state={query} />
    {query.data && <div className="finance-lookup-results">
      <p role="status">{!invoices.length && !receipts.length
        ? copyText('Không tìm thấy hồ sơ. Kiểm tra mã hoặc nhập mã khác.')
        : search.code ? phrase('Kết quả cho {0}', search.code) : copyText('Hóa đơn đang xem')}</p>
      {receipts.map(receipt => <article className="finance-lookup-result" key={receipt.id}>
        <div className="finance-lookup-result-heading"><h3>{phrase('Biên lai {0}', receipt.receipt_number)}</h3><Badge status={receipt.status} /></div>
        <p>{receipt.building_name} · {money(receipt.amount_vnd)}</p>
        <div><button className="button-secondary" type="button" onClick={() => onOpenReceipt(receipt.receipt_number)}>
          {copyText('Xem biên lai tại quầy')}
        </button></div>
      </article>)}
      {invoices.map(invoice => <InvoiceResult key={invoice.id} client={client} invoice={invoice}
        initialOpen={search.invoice_id} onStartDebtReduction={onStartDebtReduction} />)}
      {(search.page > 1 || query.data.has_more) && <nav className="finance-lookup-pagination" aria-label={copyText('Trang kết quả tra cứu')}>
        <button type="button" className="button-secondary" disabled={search.page <= 1}
          onClick={() => setSearch({ ...search, page: search.page - 1 })}>{copyText('Trang trước')}</button>
        <span>{phrase('Trang {0}', search.page)}</span>
        <button type="button" className="button-secondary" disabled={!query.data.has_more}
          onClick={() => setSearch({ ...search, page: search.page + 1 })}>{copyText('Trang sau')}</button>
      </nav>}
    </div>}
  </section>;
}
