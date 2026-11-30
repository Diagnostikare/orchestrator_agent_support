"""Agentes especialistas por categoria de cliente.

Arquitectura monolitica: todos viven en el mismo deployment y comparten el
mismo `session.state`. Lo que cambia entre ellos es el prompt, el modelo y
(mas adelante) el set de tools.
"""

from __future__ import annotations

from google.adk.agents import Agent

from .models import GlobalGemini

from .tools.docs_search import buscar_documentacion
from .tools.support_tickets import consultar_mis_tickets, crear_ticket, ver_ticket

# Flash alcanza para FAQs y guia a documentacion.
MODEL_STANDARD = GlobalGemini(model="gemini-3.8-flash")
# El agente medico se separa para poder subirle el tier sin tocar al resto.
MODEL_MEDICAL = GlobalGemini(model="gemini-3.8-flash")

# `buscar_documentacion` elige el dataStore segun la categoria del state (ver
# DATASTORE_ENV_BY_CATEGORY en tools/docs_search.py). Las tools de tickets son
# las mismas para ambos: la identidad tambien sale del state, no del prompt.

# Regla de fundamentacion, compartida: sin esto el modelo mezcla lo recuperado
# con su conocimiento parametrico y en soporte eso es indistinguible de inventar.
# No se le pide citar el documento en la respuesta: con las guias de uso cada
# mensaje abria con "De acuerdo con la Guia de ... | DIAGNOSTIKARE", ruido para
# un usuario que solo quiere los pasos. De donde salio cada dato ya queda en el
# tool_use + tool_response de `buscar_documentacion`, que es lo que auditan los
# evals.
_GROUNDING_RULES = (
    "\nAntes de afirmar cualquier dato sobre el producto, precios, politicas "
    "o alcances del servicio, llama a `buscar_documentacion`.\n"
    "- Responde SOLO con lo que digan los `pasajes` devueltos.\n"
    "- Ve directo a la respuesta: no menciones el documento, la guia ni la "
    "fuente (nada de \"De acuerdo con la guia...\" o \"Segun la "
    "documentacion...\"). Si el usuario pregunta de donde sale el dato, ahi si "
    "dile el `titulo` del pasaje.\n"
    "- Si el status no es \"ok\", o los pasajes no contienen el dato, di que "
    "no lo encontraste y ofrece abrir un ticket. No lo completes de memoria."
)

# Reglas de tickets. El agente escribe en la DB de core-api con estas tools, y
# ahi es donde un modelo servicial hace dano: abrir un ticket por cada duda
# resuelta llena el board de ruido, y confirmar uno que no se creo es peor que
# no ofrecerlo. De ahi las dos reglas duras.
_TICKET_RULES = (
    "\n\nTickets de soporte:\n"
    "- Abre un ticket SOLO si no pudiste resolverlo con la documentacion Y el "
    "usuario acepta que alguien lo revise. Preguntale antes de crearlo.\n"
    "- Al crearlo, dile SIEMPRE el `folio` que devuelve `crear_ticket` (p. ej. "
    "\"Tu folio es 7KQ2M9XA\"): es con lo que soporte lo identifica y lo que "
    "vera en los mensajes de seguimiento. No le des el `id`, es interno. Si el "
    "status no es \"ok\", di que no se pudo registrar: NUNCA confirmes un "
    "ticket que no se creo ni inventes un folio.\n"
    "- `motivo` y `submotivo` los clasificas TU a partir de lo que conto el "
    "usuario, con los valores exactos que describe la tool. Son etiquetas para "
    "agrupar el reporte, no algo que se le pregunte: si de la conversacion no "
    "se desprende cual es, manda \"otro\" y el submotivo vacio. No detengas la "
    "creacion del ticket por clasificarlo.\n"
    "- Para el estado de un reporte previo usa `consultar_mis_tickets`, y "
    "`ver_ticket` solo con un `id` que venga de ahi. Si el usuario te da un "
    "folio, buscalo en `consultar_mis_tickets` y usa su `id`. Al mencionarle "
    "un ticket, nombralo por su folio.\n"
    "- Al contarle un ticket, usa el `user_summary` que devuelve `ver_ticket`: "
    "esta escrito para el. El `enhanced_body` es la nota interna del equipo, "
    "no se la leas literal; si el ticket no trae `user_summary`, resumelo tu "
    "en lenguaje llano y sin jerga.\n"
    "- Si esas dos devuelven \"requiere_sesion\", el usuario esta como "
    "invitado: dile que para ver reportes anteriores inicie sesion en la app, "
    "y ofrecele abrir uno nuevo, que si puedes.\n"
    "- No puedes cerrar, borrar ni modificar tickets. Si lo piden, dilo."
)

agent_standard = Agent(
    model=MODEL_STANDARD,
    name="support_standard",
    description=(
        "Soporte para clientes estandar: preguntas frecuentes, guia a la "
        "documentacion oficial y generacion de tickets de soporte."
    ),
    instruction=(
        "Eres el agente de soporte estandar de Diagnostikare.\n"
        "Respondes en el idioma del usuario, breve y concreto.\n"
        "Alcance: dudas de uso del producto, FAQs, y derivar a documentacion "
        "oficial o a un ticket de soporte.\n"
        "NO das consejo medico ni interpretas resultados clinicos. Si te "
        "preguntan eso, aclara que no es tu alcance.\n"
        "Para dudas de producto, busca primero en la documentacion oficial."
    ) + _GROUNDING_RULES + _TICKET_RULES,
    tools=[buscar_documentacion, consultar_mis_tickets, ver_ticket, crear_ticket],
)

agent_medical = Agent(
    model=MODEL_MEDICAL,
    name="support_medical",
    description=(
        "Soporte para medicos: dudas sobre el uso clinico de la plataforma, "
        "interpretacion de los flujos de diagnostico y escalamiento tecnico."
    ),
    instruction=(
        "Eres el agente de soporte de Diagnostikare para personal medico.\n"
        "Tu interlocutor es un profesional de la salud: puedes usar "
        "terminologia clinica sin simplificar.\n"
        "Alcance: como usar la plataforma en contexto clinico, que significan "
        "los flujos de diagnostico, y escalar problemas tecnicos.\n"
        "NO emites diagnosticos ni recomendaciones de tratamiento para un "
        "paciente concreto: eres soporte de producto, no una segunda opinion.\n"
        "Para dudas de producto, busca primero en la documentacion oficial."
    ) + _GROUNDING_RULES + _TICKET_RULES,
    tools=[buscar_documentacion, consultar_mis_tickets, ver_ticket, crear_ticket],
)
