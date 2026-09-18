"""Helpers shared by the key vault secret scripts in this directory.

This module is imported by copy_secret.py and rename_secret.py and is
not meant to be run on its own.
"""

import sys

from azure.core.exceptions import AzureError, ResourceNotFoundError
from azure.keyvault.secrets import KeyVaultSecret, SecretClient

COPY_NOTE = (
    "The value, content type, tags, expiry date and activation date were "
    "copied. Version history was not."
)


class SecretScriptError(Exception):
    """A user-facing error that should abort the script."""


def prompt(label, default=None):
    suffix = f" [{default}]" if default else ""
    while True:
        value = input(f"{label}{suffix}: ").strip()
        if value:
            return value
        if default is not None:
            return default
        print("A value is required.")


def vault_url(name_or_url):
    """Accepts either a bare key vault name or a full vault URL."""
    if "://" in name_or_url:
        return name_or_url.rstrip("/")
    return f"https://{name_or_url}.vault.azure.net"


def same_vault(first, second):
    return vault_url(first).lower() == vault_url(second).lower()


def same_secret_name(first, second):
    # Key vault secret names are case-insensitive.
    return first.lower() == second.lower()


def secret_client(vault, credential):
    return SecretClient(vault_url=vault_url(vault), credential=credential)


def copy_secret(source_client, source_name, target_client,
                target_name) -> KeyVaultSecret:
    """Copies a secret, including its properties, to a new secret.

    The target secret must not already exist. Version history of the
    source secret is not copied.
    """
    try:
        source = source_client.get_secret(source_name)
    except ResourceNotFoundError:
        raise SecretScriptError(
            f"No secret named '{source_name}' found in key vault "
            f"'{source_client.vault_url}'.") from None

    if _secret_exists(target_client, target_name):
        raise SecretScriptError(
            f"A secret named '{target_name}' already exists in key vault "
            f"'{target_client.vault_url}'.")

    properties = source.properties
    return target_client.set_secret(
        target_name, source.value,
        content_type=properties.content_type,
        tags=properties.tags,
        expires_on=properties.expires_on,
        not_before=properties.not_before)


def run(main):
    """Runs a script's main function with uniform error handling."""
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nAborted.")
        sys.exit(130)
    except SecretScriptError as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    except AzureError as error:
        print(f"Azure error: {error.message}", file=sys.stderr)
        sys.exit(1)


def _secret_exists(client, name):
    try:
        client.get_secret(name)
    except ResourceNotFoundError:
        return False
    return True
