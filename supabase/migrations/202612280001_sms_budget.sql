-- Only the service-side Edge Function can reserve SMS sends or grant a change.
-- A single project-wide budget matches the one-account trial. Reapplying never resets it.
begin;
create schema if not exists hoshi_private;
revoke all on schema hoshi_private from public, anon, authenticated;
create table if not exists hoshi_private.sms_budget (
  singleton boolean primary key default true check (singleton),
  last_send timestamptz,
  send_times timestamptz[] not null default '{}',
  proof_attempts timestamptz[] not null default '{}',
  target_mac text,
  deadline timestamptz
);
alter table hoshi_private.sms_budget enable row level security;
revoke all on hoshi_private.sms_budget from public, anon, authenticated;
insert into hoshi_private.sms_budget (singleton) values (true) on conflict do nothing;

create or replace function public.hoshi_sms_check(operation text, target text default null)
returns boolean language plpgsql security definer set search_path = '' as $$
declare
  budget hoshi_private.sms_budget%rowtype;
  now_at timestamptz;
begin
  if operation = 'probe' then
    return exists (select 1 from hoshi_private.sms_budget where singleton);
  end if;
  select * into strict budget from hoshi_private.sms_budget where singleton for update;
  now_at := clock_timestamp();
  if operation = 'attempt' then
    budget.proof_attempts := array(select t from unnest(budget.proof_attempts) t
                                  where t > now_at - interval '10 minutes');
    if cardinality(budget.proof_attempts) >= 5 then return false; end if;
    update hoshi_private.sms_budget set proof_attempts = array_append(budget.proof_attempts, now_at);
    return true;
  end if;
  if operation in ('grant', 'rebind') then
    if target is null or target !~ '^[a-f0-9]{64}$' then return false; end if;
    if operation = 'grant' then
      update hoshi_private.sms_budget set target_mac = target, deadline = now_at + interval '5 minutes';
      return true;
    end if;
    if budget.target_mac is distinct from target or budget.deadline is null
       or budget.deadline <= now_at then return false; end if;
  end if;
  if operation is null or operation not in ('login', 'bind', 'rebind') then return false; end if;
  budget.send_times := array(select t from unnest(budget.send_times) t
                            where t > now_at - interval '24 hours');
  if budget.last_send > now_at - interval '60 seconds'
     or cardinality(budget.send_times) >= 12
     or (select count(*) from unnest(budget.send_times) t where t > now_at - interval '1 hour') >= 5
  then return false; end if;
  -- Reserve before contacting the provider. Indeterminate deliveries consume budget.
  update hoshi_private.sms_budget set last_send = now_at,
    send_times = array_append(budget.send_times, now_at),
    target_mac = case when deadline > now_at then target_mac end,
    deadline = case when deadline > now_at then deadline end;
  return true;
end;
$$;
revoke all on function public.hoshi_sms_check(text, text) from public, anon, authenticated;
grant execute on function public.hoshi_sms_check(text, text) to service_role;
commit;
