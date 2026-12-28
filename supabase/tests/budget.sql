-- Run in a disposable PostgreSQL test database after the migration.
begin;
do $$
declare
  mac text := repeat('a', 64);
  n integer;
begin
  if has_function_privilege('anon', 'public.hoshi_sms_check(text,text)', 'execute')
     or has_function_privilege('authenticated', 'public.hoshi_sms_check(text,text)', 'execute')
     or not has_function_privilege('service_role', 'public.hoshi_sms_check(text,text)', 'execute')
  then raise exception 'incorrect grants'; end if;
  if not public.hoshi_sms_check('probe') or public.hoshi_sms_check('typo')
     or public.hoshi_sms_check('rebind', mac) or public.hoshi_sms_check('grant', null)
  then raise exception 'invalid requests'; end if;
  for n in 1..5 loop
    if not public.hoshi_sms_check('attempt') then raise exception 'early lockout'; end if;
  end loop;
  if public.hoshi_sms_check('attempt') then raise exception 'too many attempts'; end if;
  if not public.hoshi_sms_check('grant', mac) then raise exception 'grant failed'; end if;
  if public.hoshi_sms_check('rebind', repeat('b', 64)) then raise exception 'wrong number'; end if;
  if not public.hoshi_sms_check('rebind', mac) then raise exception 'change failed'; end if;
  if public.hoshi_sms_check('login') then raise exception 'cooldown bypassed'; end if;
  update hoshi_private.sms_budget set last_send = null, deadline = now() - interval '1 second';
  if public.hoshi_sms_check('rebind', mac) then raise exception 'expired grant'; end if;
  for n in 1..4 loop
    update hoshi_private.sms_budget set last_send = null;
    if not public.hoshi_sms_check('login') then raise exception 'login failed'; end if;
  end loop;
  update hoshi_private.sms_budget set last_send = null;
  if public.hoshi_sms_check('bind') then raise exception 'hourly limit bypassed'; end if;
  update hoshi_private.sms_budget set send_times = array_fill(now() - interval '2 hours', array[12]);
  if public.hoshi_sms_check('login') then raise exception 'daily limit bypassed'; end if;
  update hoshi_private.sms_budget set send_times = array_fill(now() - interval '25 hours', array[12]);
  if not public.hoshi_sms_check('bind') then raise exception 'daily limit not released'; end if;
end $$;
rollback;
