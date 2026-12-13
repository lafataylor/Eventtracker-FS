import { useEffect } from 'react';
import { useRouter } from 'next/router';
import { ADMIN_LANDING_PATH } from '../../utils/adminMenu';

// Opening Admin ( /admin, the PWA start, and the post-login bounce) lands
// on Events (owner 2026-12-13). The accounts list moved to /admin/accounts.
const Index = () => {
  const router = useRouter();

  useEffect(() => {
    router.replace(ADMIN_LANDING_PATH);
  }, [router]);

  return null;
};

export default Index;
