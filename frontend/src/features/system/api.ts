import { useQuery } from '@tanstack/react-query';
import { samFetch } from '@/api/client';

export interface Health {
  status: string;
  version: string;
  network_mode: string;
}

export interface OperationInfo {
  name: string;
  retry_safe: boolean;
  execution: string;
}

export interface Capabilities {
  operations: OperationInfo[];
  network_modes: string[];
  event_streaming: boolean;
  inference: { available: boolean; detail: string };
}

export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: () => samFetch<Health>({ url: '/health', method: 'GET' }),
    refetchInterval: 15_000,
  });
}

export function useCapabilities() {
  return useQuery({
    queryKey: ['capabilities'],
    queryFn: () => samFetch<Capabilities>({ url: '/capabilities', method: 'GET' }),
    refetchInterval: 30_000,
  });
}
