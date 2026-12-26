Synthetic sessions only. Tested local role checks, revocation and forced RLS on audit. OIDC, provisioning and isolation of control-plane tables remain open.

Follow-up f65b9c6 added forced RLS on keys and memberships. The test suite verifies unscoped queries and another project cannot see these rows. Local sessions still use synthetic identities.
