import React from 'react';
import { message as copyText } from '../preferences/messages.js';

const LazyRetryContext = typeof React.createContext === 'function'
  ? React.createContext(0)
  : null;

export function lazyNamed(loader, exportName = 'default') {
  const byAttempt = new Map();
  const getLazyForAttempt = attempt => {
    if (byAttempt.has(attempt)) return byAttempt.get(attempt);
    if (byAttempt.size >= 4) {
      const oldestKey = byAttempt.keys().next().value;
      byAttempt.delete(oldestKey);
    }
    const Created = React.lazy(() => loader().then(mod => ({
      default: exportName === 'default' ? mod.default : mod[exportName],
    })));
    byAttempt.set(attempt, Created);
    return Created;
  };
  function RetryableLazyWrapper(props) {
    const attempt = LazyRetryContext && typeof React.useContext === 'function'
      ? React.useContext(LazyRetryContext)
      : 0;
    const Current = getLazyForAttempt(attempt);
    return <Current {...props} />;
  }
  if (exportName && exportName !== 'default') {
    Object.defineProperty(RetryableLazyWrapper, 'name', { value: exportName });
  }
  return RetryableLazyWrapper;
}

export class LazySection extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, attempt: 0 };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidUpdate(prevProps) {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState(prev => ({ hasError: false, attempt: prev.attempt + 1 }));
    }
  }

  render() {
    if (this.state.hasError) {
      if (this.props.silentOnError) return null;
      return (
        <section className="surface empty-state" role="alert">
          <p>{copyText('Không thể tải màn hình này. Kiểm tra kết nối mạng rồi thử lại.')}</p>
          <button
            type="button"
            className="button-secondary"
            onClick={() => this.setState(prev => ({ hasError: false, attempt: prev.attempt + 1 }))}
          >
            {copyText('Thử lại')}
          </button>
        </section>
      );
    }
    const fallback = this.props.fallback === undefined
      ? <p role="status">{copyText('Đang tải màn hình…')}</p>
      : this.props.fallback;
    const suspenseTree = (
      <React.Suspense key={this.state.attempt} fallback={fallback}>
        {this.props.children}
      </React.Suspense>
    );
    return LazyRetryContext
      ? <LazyRetryContext.Provider value={this.state.attempt}>{suspenseTree}</LazyRetryContext.Provider>
      : suspenseTree;
  }
}
