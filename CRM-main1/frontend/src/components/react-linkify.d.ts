declare module 'react-linkify' {
  import * as React from 'react';
  interface LinkifyProps {
    children?: React.ReactNode;
    componentDecorator?: (
      decoratedHref: string,
      decoratedText: string,
      key: number
    ) => React.ReactNode;
  }
  const Linkify: React.FC<LinkifyProps>;
  export default Linkify;
}