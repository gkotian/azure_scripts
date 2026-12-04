#!/usr/bin/env python

from typing import Optional

import os
import subprocess


DEFAULT_MESSAGE_TTL_MINUTES = 10


class AZError(Exception):
    pass


def az(*args, file='', **popen_kwargs) -> Optional[str]:
    args = list(args)
    args.insert(0, '/usr/bin/az')
    popen_kwargs['stdout'] = subprocess.PIPE
    popen_kwargs['stderr'] = subprocess.PIPE
    proc = subprocess.Popen(args, **popen_kwargs)
    (stdout, stderr) = proc.communicate()
    str_stdout = stdout.decode(errors='replace')
    str_stderr = stderr.decode(errors='replace')
    if proc.returncode != 0:
        raise AZError(' '.join(args), str_stderr)

    if file != '':
        with open(file, 'w') as f:
            f.write(str_stdout.rstrip('\n'))
    else:
        return str_stdout.rstrip('\n')


def add_permission(app_id, scope, role, tmp_dir):
    args = ['role', 'assignment', 'create', f'--scope={scope}',
        f'--role={role}', f'--assignee={app_id}']
    rsp_file = os.path.join(tmp_dir,
        f'{app_id}-role-assignment-create-rsp.json')
    az(*args, file=rsp_file)


def get_topic_subscription_names(azure_subscription_id, resource_group,
        namespace, topic):
    names = az('servicebus', 'topic', 'subscription', 'list',
        f'--subscription={azure_subscription_id}',
        f'--resource-group={resource_group}',
        f'--namespace-name={namespace}', f'--topic-name={topic}',
        '--query=[].name', '--output=tsv')
    return (names or '').split()


def create_topic_subscription(azure_subscription_id, resource_group,
        namespace, topic, name, message_ttl_minutes, tmp_dir):
    rsp_file = os.path.join(tmp_dir,
        f'{namespace}-{topic}-{name}-subscription-create-rsp.json')
    az('servicebus', 'topic', 'subscription', 'create',
        f'--subscription={azure_subscription_id}',
        f'--resource-group={resource_group}',
        f'--namespace-name={namespace}', f'--topic-name={topic}',
        f'--name={name}',
        f'--default-message-time-to-live=PT{message_ttl_minutes}M',
        file=rsp_file)


def get_assignee_display_name(app_id, is_human_user):
    if is_human_user:
        lookup_commands = [
            ('ad', 'user', 'show', f'--id={app_id}'),
        ]
    else:
        lookup_commands = [
            ('ad', 'app', 'show', f'--id={app_id}'),
            ('ad', 'sp', 'show', f'--id={app_id}'),
        ]

    for lookup_command in lookup_commands:
        try:
            display_name = az(
                *lookup_command, '--query=displayName', '--output=tsv')
        except AZError:
            continue

        display_name = (display_name or '').strip()
        if display_name:
            return display_name

    return '<name unavailable>'


def confirm_planned_changes(app_id, dev_or_prod, access_type, resource_group,
        namespace, assignments, is_human_user, subscription_name=None,
        message_ttl_minutes=None, topics_to_subscribe=(),
        topics_already_subscribed=()):
    principal_type = 'human user' if is_human_user else 'app registration'
    display_name = get_assignee_display_name(app_id, is_human_user)

    print()
    print("Summary of planned changes:")
    print(f"  Assignee: {app_id} ({principal_type} '{display_name}')")
    print(f"  Environment: {dev_or_prod}")
    print(f"  Permission type: {access_type}")
    print(f"  Resource group: {resource_group}")
    print(f"  Service bus namespace: {namespace}")
    print("  Role assignments to create:")
    for index, (role, summary_target, _success_target, _scope) in enumerate(
            assignments, start=1):
        print(f"    {index}. Role: {role}")
        print(f"       Target: {summary_target}")
    if topics_to_subscribe:
        print("  Topic subscriptions to create:")
        for index, topic in enumerate(topics_to_subscribe, start=1):
            print(f"    {index}. Name: {subscription_name}")
            print(f"       Topic: {topic}")
            print("       Default message TTL: "
                f"{message_ttl_minutes} minutes")
    for topic in topics_already_subscribed:
        print(f"  Subscription '{subscription_name}' already exists under "
            f"topic '{topic}'; leaving it unchanged.")
    print()

    answer = input("Proceed? [Y/n]: ").strip().lower()
    return answer in ('', 'y', 'yes')


def get_service_bus_details(dev_or_prod):
    return "TODO", "TODO", "TODO"


def run(app_id, dev_or_prod, topics, is_human_user=False,
        access_type='receiver', subscription_name=None,
        message_ttl_minutes=DEFAULT_MESSAGE_TTL_MINUTES):
    subscription_id, resource_group, namespace = get_service_bus_details(
        dev_or_prod)

    if access_type not in ('receiver', 'sender'):
        raise ValueError("access_type must be 'receiver' or 'sender'.")

    # Use topics = ['*'] to grant namespace-wide receiver permission.
    # This is only allowed for human users on the dev service bus.
    namespace_wide_receiver = topics == ['*']
    if '*' in topics and not namespace_wide_receiver:
        raise ValueError("'*' cannot be combined with other topics.")
    if namespace_wide_receiver and access_type != 'receiver':
        raise ValueError(
            "Namespace-wide permission (topics=['*']) is only supported for "
            "receiver access.")
    if namespace_wide_receiver:
        if not is_human_user:
            raise ValueError(
                "Namespace-wide receiver permission (topics=['*']) is only "
                "allowed for human users, not app registrations.")
        if dev_or_prod != 'dev':
            raise ValueError(
                "Namespace-wide receiver permission (topics=['*']) is only "
                "allowed for the dev service bus.")

    # A receiver reads from a subscription under the topic, never from the
    # topic itself, so optionally create that subscription as well.
    if subscription_name:
        if access_type != 'receiver':
            raise ValueError(
                "A subscription can only be created for receiver access.")
        if namespace_wide_receiver:
            raise ValueError(
                "A subscription cannot be created for namespace-wide "
                "permission (topics=['*']).")
        if message_ttl_minutes < 1:
            raise ValueError("message_ttl_minutes must be at least 1.")

    tmp_dir = '/tmp'

    namespace_scope = f'/subscriptions/{subscription_id}/resourceGroups/{resource_group}/providers/Microsoft.ServiceBus/namespaces/{namespace}'
    assignments = []

    if access_type == 'receiver':
        namespace_role = 'Reader'
        assignments.append(
            (namespace_role, "the service bus namespace itself",
                f"service bus namespace '{namespace}'", namespace_scope))

        receiver_role = 'Azure Service Bus Data Receiver'
        if namespace_wide_receiver:
            assignments.append(
                (receiver_role,
                    "the service bus namespace (all topics)",
                    f"service bus namespace '{namespace}' (all topics)",
                    namespace_scope))
        else:
            for topic in topics:
                topic_scope = namespace_scope + f'/topics/{topic}'
                assignments.append(
                    (receiver_role,
                        f"topic '{topic}' under the service bus namespace",
                        f"topic '{topic}' under service bus namespace "
                        f"'{namespace}'",
                        topic_scope))
    else:
        sender_role = 'Azure Service Bus Data Sender'
        for topic in topics:
            topic_scope = namespace_scope + f'/topics/{topic}'
            assignments.append(
                (sender_role,
                    f"topic '{topic}' under the service bus namespace",
                    f"topic '{topic}' under service bus namespace '{namespace}'",
                    topic_scope))

    topics_to_subscribe = []
    topics_already_subscribed = []
    if subscription_name:
        for topic in topics:
            existing_names = get_topic_subscription_names(subscription_id,
                resource_group, namespace, topic)
            # Service bus entity names are case-insensitive.
            if subscription_name.lower() in (
                    name.lower() for name in existing_names):
                topics_already_subscribed.append(topic)
            else:
                topics_to_subscribe.append(topic)

    if not confirm_planned_changes(app_id, dev_or_prod, access_type,
            resource_group, namespace, assignments, is_human_user,
            subscription_name, message_ttl_minutes, topics_to_subscribe,
            topics_already_subscribed):
        print("Cancelled.")
        return

    for role, _summary_target, success_target, scope in assignments:
        add_permission(app_id, scope, role, tmp_dir)
        print(f"Added role '{role}' for {success_target}")

    for topic in topics_to_subscribe:
        create_topic_subscription(subscription_id, resource_group, namespace,
            topic, subscription_name, message_ttl_minutes, tmp_dir)
        print(f"Created subscription '{subscription_name}' for topic "
            f"'{topic}' under service bus namespace '{namespace}' "
            f"(default message TTL: {message_ttl_minutes} minutes)")


def main():
    app_id = input("Enter app ID (or user's object ID for human users): ")
    if not app_id.strip():
        print("Error: app ID is required.")
        return
    app_id = app_id.strip()

    dev_or_prod = input("Enter environment (dev/prod): ").strip().lower()
    if dev_or_prod not in ('dev', 'prod'):
        print("Error: environment must be 'dev' or 'prod'.")
        return

    is_human = input("Is this a human user? (yes/no): ").strip().lower()
    if is_human not in ('yes', 'no'):
        print("Error: please answer 'yes' or 'no'.")
        return
    is_human_user = is_human == 'yes'

    access_type = input(
        "Enter permission type (receiver/sender) [receiver]: ").strip().lower()
    if not access_type:
        access_type = 'receiver'
    if access_type not in ('receiver', 'sender'):
        print("Error: permission type must be 'receiver' or 'sender'.")
        return

    if access_type == 'receiver' and is_human_user and dev_or_prod == 'dev':
        prompt = "Enter topic names (comma-separated, or * for all topics): "
    else:
        prompt = "Enter topic names (comma-separated): "

    topics_input = input(prompt)
    topics = [t.strip() for t in topics_input.split(',') if t.strip()]

    if '*' in topics and len(topics) > 1:
        print("Error: '*' cannot be combined with other topics.")
        return

    if '*' in topics and access_type != 'receiver':
        print("Error: '*' is only supported for receiver permission.")
        return

    if not topics:
        print("No topics specified. Exiting.")
        return

    subscription_name = None
    message_ttl_minutes = DEFAULT_MESSAGE_TTL_MINUTES
    if access_type == 'receiver' and '*' not in topics:
        subscription_name = input(
            "Enter subscription name to create under each topic "
            "(leave empty to skip): ").strip()
        if subscription_name:
            ttl_input = input(
                "Enter default message TTL in minutes "
                f"[{DEFAULT_MESSAGE_TTL_MINUTES}]: ").strip()
            if ttl_input:
                if not ttl_input.isdigit() or int(ttl_input) < 1:
                    print("Error: TTL must be a whole number of minutes, "
                        "at least 1.")
                    return
                message_ttl_minutes = int(ttl_input)

    run(app_id, dev_or_prod, topics, is_human_user, access_type,
        subscription_name or None, message_ttl_minutes)


if __name__ == '__main__':
    main()
