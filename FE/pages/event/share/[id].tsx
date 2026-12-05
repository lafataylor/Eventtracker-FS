import React from 'react';
import { useRouter } from 'next/router';
import EventService from '../../../services/lib/event';
import { Event } from '../../../interface/objects/simpleObject';
import Head from 'next/head';
import { sharedEventCityPath } from '../../../utils/utils';
import { cityEventDeepLinkPath } from '../../../utils/eventDetailDeepLink';

// OG/share landing. Humans redirect into the event's city page with
// ?event=:id so details stay an in-app overlay on that city — not Home
// (Mexico City) nested under /event/share/:id, which showed the wrong
// list behind the sheet and could break out of an iOS home-screen web
// clip back to its start city (LAF-183). Crawlers still get the meta tags.
const EventDetailsPage = ({ event }: { event: Event | null }) => {
  const router = useRouter();

  React.useEffect(() => {
    if (!event) return;

    const language =
      event.viewing_language === 'es' ||
      (typeof window !== 'undefined' &&
        window.localStorage.getItem('language') === 'es')
        ? 'es'
        : 'en';

    const path = sharedEventCityPath(event, language);
    router.replace(cityEventDeepLinkPath(path, event.id));
  }, [event, router]);

  return (
    <>
      {event ? (
        <Head>
          <title>{event.name}</title>
          <meta property="og:title" content={'lafaslist'} />
          <meta property="og:image" content={event.orig_thumb} />
          <meta
            property="og:url"
            content={`https://lafaslist.com/event/share/${event.id}/`}
          />
          <meta
            property="og:description"
            content={`Check out this event on lafaslist!: ${event.name}`}
          />
          <meta name="twitter:card" content="summary_large_image" />
          <meta name="twitter:title" content={'lafaslist'} />
          <meta name="twitter:image" content={event.orig_thumb} />
          <meta
            name="twitter:description"
            content={`Check out this event on lafaslist!: ${event.name}`}
          />
        </Head>
      ) : (
        <Head>
          <title>Loading...</title>
        </Head>
      )}
      <div className="min-h-screen w-full bg-midnight" aria-busy="true" />
    </>
  );
};

export const getServerSideProps = async (context: {
  params: { id: string };
}) => {
  const { id } = context.params;
  let event: Event | null = null;

  try {
    const res = await EventService.getEvent({ id });
    if (res.status === 200) {
      event = res.data as Event;
    }
  } catch (error) {
    console.error('Error fetching event:', error);
  }

  return {
    props: {
      event,
    },
  };
};

export default EventDetailsPage;
