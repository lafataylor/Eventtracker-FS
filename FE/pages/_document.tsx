import { Html, Head, Main, NextScript } from 'next/document';

export default function Document() {
  return (
    <Html lang="en">
      <Head>
        {/* Manifest link is set in _app from the current path so Add to
            Home Screen keeps start_url on that city or /admin/ (LAF-184 /
            LAF-209). Scope stays site-wide via the dynamic /api/manifest. */}
        <meta name="theme-color" content="#0B0B0B" />
        <meta name="mobile-web-app-capable" content="yes" />
        <meta name="apple-mobile-web-app-capable" content="yes" />
        <meta name="apple-mobile-web-app-title" content="Lafa's List" />
        <meta
          name="apple-mobile-web-app-status-bar-style"
          content="black-translucent"
        />
        <link rel="apple-touch-icon" href="/favicon-96x96.png" />
      </Head>
      <body className="default-theme h-full">
        <Main />
        <NextScript />
      </body>
    </Html>
  );
}
