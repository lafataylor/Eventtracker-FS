import { Html, Head, Main, NextScript } from 'next/document';

export default function Document() {
  return (
    <Html lang="en">
      <Head>
        {/* Site-wide PWA scope so an iOS home-screen icon saved on
            /losangeles/ can still switch to /tokyo/ in-app. Without
            scope "/", city hops open Safari over the web clip and its
            X returns to the start city (LAF-183). */}
        <link rel="manifest" href="/manifest.webmanifest" />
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
