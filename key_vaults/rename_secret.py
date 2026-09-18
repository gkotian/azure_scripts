#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "azure-identity",
#   "azure-keyvault-secrets",
# ]
# ///
"""Renames a secret in a key vault.

Key vaults do not support renaming natively, so this copies the secret
to the new name and then soft-deletes the old one.
"""

from azure.identity import DefaultAzureCredential

import kv_common as kv


def main():
    vault = kv.prompt("Key vault")
    old_name = kv.prompt("Current secret name")
    new_name = kv.prompt("New secret name")

    if kv.same_secret_name(old_name, new_name):
        raise kv.SecretScriptError(
            "The new name is the same as the current name. Nothing to do.")

    client = kv.secret_client(vault, DefaultAzureCredential())
    kv.copy_secret(client, old_name, client, new_name)
    client.begin_delete_secret(old_name)

    print(f"Renamed secret '{old_name}' to '{new_name}' in key vault "
          f"'{vault}'.")
    print(kv.COPY_NOTE)
    print("The old secret is soft-deleted; it can still be recovered or "
          "purged until the retention period expires.")


if __name__ == "__main__":
    kv.run(main)
