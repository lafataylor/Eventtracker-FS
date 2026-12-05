import React from 'react';
import Head from 'next/head';
import { useRouter } from 'next/router';
import '../styles/globals.css';
import '../styles/radar.css';
import '@fontsource/montserrat';
import '@fontsource/montserrat/500.css';
import '@fontsource/montserrat/600.css';
import '@fontsource/montserrat/700.css';
import '@fontsource/montserrat/800.css';
import { AppProps } from 'next/app';
import Layout from '../layout/Layout';
import { GoogleAnalytics } from 'nextjs-google-analytics';
import { pwaManifestHref } from '../utils/locationSlug';

function MyApp({ Component, pageProps }: AppProps) {
  const router = useRouter();
  // City path → manifest start_url for that city; other pages → "/".
  const manifestHref = pwaManifestHref(router.asPath || '/');

  return (
    <Layout>
      <Head>
        <link rel="manifest" href={manifestHref} key="web-manifest" />
      </Head>
      <GoogleAnalytics trackPageViews />
      <Component {...pageProps} />
    </Layout>
  );
}

export default MyApp;
