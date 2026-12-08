import React, { useEffect, useState } from 'react';
import { Gift, Sparkles, Store } from 'lucide-react';
import { codeLabel, message as copyText } from '../preferences/messages.js';

export function ResidentCommercialQuickStrip({ client, unitId, onOpenCommercial }) {
  const [state, setState] = useState({ items: [], loading: true });

  useEffect(() => {
    if (!client?.getResidentBusinessRecommendations) {
      setState({ items: [], loading: false });
      return undefined;
    }
    const controller = new AbortController();
    client.getResidentBusinessRecommendations({ unitId: unitId || undefined, limit: 3, signal: controller.signal })
      .then(res => {
        if (!controller.signal.aborted) {
          setState({ items: Array.isArray(res?.items) ? res.items : [], loading: false });
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setState({ items: [], loading: false });
      });
    return () => controller.abort();
  }, [client, unitId]);

  if (state.loading || !state.items.length) {
    return (
      <section className="surface portal-record" aria-label={copyText('Tiện ích & Cửa hàng nội khu')}>
        <div className="portal-record-head">
          <h2><Store size={18} aria-hidden="true" />{copyText('Tiện ích & Cửa hàng nội khu')}</h2>
          {onOpenCommercial && (
            <button type="button" className="button-secondary" onClick={onOpenCommercial}>
              {copyText('Mở danh bạ & Đề xuất tiện ích')}
            </button>
          )}
        </div>
        <p>{copyText('Tra cứu cơ sở kinh doanh đã xác minh giấy phép và bình chọn mở thêm tiện ích mới cho tòa nhà.')}</p>
      </section>
    );
  }

  return (
    <section className="surface portal-record" aria-label={copyText('Gợi ý tiện ích nội khu cho căn hộ')}>
      <div className="portal-record-head">
        <h2><Sparkles size={18} aria-hidden="true" />{copyText('Cửa hàng & Ưu đãi nội khu gợi ý cho bạn')}</h2>
        {onOpenCommercial && (
          <button type="button" className="button-secondary" onClick={onOpenCommercial}>
            {copyText('Xem tất cả & Bình chọn tiện ích')}
          </button>
        )}
      </div>
      <div className="portal-grid">
        {state.items.map(store => (
          <article key={store.id} className="portal-payment-card is-primary">
            <div className="portal-payment-card-heading">
              <Store size={17} aria-hidden="true" />
              <strong>{store.brand_name}</strong>
            </div>
            <small>{codeLabel(store.category)} · {[store.building_code, store.floor_label].filter(Boolean).join(' · ') || copyText('Nội khu')}</small>
            {store.resident_perk && <p><Gift size={14} aria-hidden="true" /> {store.resident_perk}</p>}
            {store.recommendation_reasons?.length > 0 && (
              <small>{store.recommendation_reasons.join(' · ')}</small>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}
