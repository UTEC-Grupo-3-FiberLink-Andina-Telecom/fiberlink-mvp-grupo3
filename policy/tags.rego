package main

import rego.v1

requeridas := {"proyecto", "entorno", "owner"}

cambia(r) if {
	some a in r.change.actions
	a in {"create", "update"}
}

deny contains msg if {
	some r in input.resource_changes
	cambia(r)
	startswith(r.type, "azurerm_")
	is_object(r.change.after.tags)
	faltan := requeridas - {k | some k, _ in r.change.after.tags}
	count(faltan) > 0
	msg := sprintf("%s sin etiquetas obligatorias %v", [r.address, faltan])
}
