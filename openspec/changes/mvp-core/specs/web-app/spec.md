# Spec Delta

## Purpose

Interface web responsiva em PT-BR do Radar Acadêmico, instalável como PWA, com captura rápida a partir de qualquer tela e do menu de compartilhamento do celular.

## ADDED Requirements

### Requirement: Idioma e fuso da interface
Todo texto da interface MUST estar em PT-BR e toda data e hora exibida MUST estar em `America/Manaus`, independentemente do fuso do dispositivo.

#### Scenario: Dispositivo em outro fuso
- **WHEN** o navegador está configurado em `America/Sao_Paulo` e um prazo é 11/12 23:59 em Manaus
- **THEN** a interface exibe "sex., 11/12, 23:59"

#### Scenario: Prazo relativo
- **WHEN** um prazo cai no dia seguinte
- **THEN** o card exibe também o rótulo "amanhã"

### Requirement: Tela de login
A tela de login MUST oferecer "Entrar com Google" e, somente quando o modo dev estiver habilitado, um campo de e-mail para login de desenvolvimento; usuários não autenticados MUST ser redirecionados para ela.

#### Scenario: Acesso sem sessão
- **WHEN** um visitante sem sessão abre a tela inicial
- **THEN** ele é levado à tela de login

#### Scenario: Modo dev desabilitado
- **WHEN** o modo dev está desabilitado
- **THEN** o campo de login de desenvolvimento não aparece

### Requirement: Barra superior com Nova Captura
Todas as telas autenticadas MUST ter uma barra superior com o botão destacado "Nova Captura (Colar Texto / PDF)" que abre um painel para colar texto, anexar PDF ou imagem e, opcionalmente, escolher a disciplina.

#### Scenario: Colar mensagem
- **WHEN** o usuário cola um texto no painel e confirma
- **THEN** a captura é enviada, o painel mostra "Processando…" e, ao concluir, informa quantos itens foram criados ou mesclados, ou que a mensagem foi ignorada

#### Scenario: Erro de IA não configurada
- **WHEN** o envio recebe o erro `AI_NOT_CONFIGURED`
- **THEN** o painel exibe uma mensagem em PT-BR explicando que a chave da IA não está configurada no servidor

#### Scenario: Celular
- **WHEN** a tela tem menos de 640 px de largura
- **THEN** o botão continua visível na barra, em forma compacta com ícone e rótulo "Capturar"

### Requirement: Radar Urgente
A tela inicial MUST mostrar o Radar Urgente com os itens dos próximos 7 dias e atrasados, cada um com cor da disciplina, categoria, prazo e um selo visual "Data inferida pela IA" quando o prazo não foi verificado, com ação para confirmar ou corrigir a data.

#### Scenario: Selo de data inferida
- **WHEN** um item urgente tem `is_date_inferred = true` e `is_verified = false`
- **THEN** o card mostra o selo "Data inferida pela IA" e os botões "Confirmar" e "Corrigir data"

#### Scenario: Confirmar data
- **WHEN** o usuário clica em "Confirmar"
- **THEN** o selo some sem recarregar a página

#### Scenario: Radar vazio
- **WHEN** não há itens urgentes
- **THEN** a seção exibe "Nada vencendo nos próximos 7 dias"

### Requirement: Quadro Kanban
A tela inicial MUST oferecer o Quadro Kanban com as colunas "Inbox", "A Fazer", "Fazendo" e "Concluído", permitindo mover cards entre colunas por arrastar no desktop e por menu de ação no celular, e filtrar por disciplina e categoria.

#### Scenario: Mover card
- **WHEN** o usuário arrasta um card de "A Fazer" para "Fazendo"
- **THEN** o card muda de coluna imediatamente e o novo estado é salvo; se o salvamento falhar, o card volta e um aviso é exibido

#### Scenario: Arquivar
- **WHEN** o usuário escolhe "Arquivar" no menu do card
- **THEN** o card sai do quadro

### Requirement: Biblioteca de PDFs
A tela inicial MUST oferecer a Biblioteca agrupada por disciplina, com a cor de cada disciplina, ícone por tipo de arquivo e abertura do material em nova aba.

#### Scenario: Abrir material
- **WHEN** o usuário clica em um PDF do Drive
- **THEN** o link abre em nova aba

### Requirement: Navegação entre as três visões
A tela inicial MUST permitir alternar entre Radar Urgente, Quadro Kanban e Biblioteca, por abas no celular e com o Radar sempre visível no desktop.

#### Scenario: Celular
- **WHEN** a tela tem menos de 768 px de largura
- **THEN** as três visões aparecem como abas, abrindo no Radar Urgente

### Requirement: Gestão de disciplinas na interface
A interface MUST permitir sincronizar o Classroom, criar disciplina, entrar por código de convite, copiar o código de convite de uma disciplina e mudar sua cor.

#### Scenario: Sincronizar
- **WHEN** o usuário clica em "Sincronizar Classroom"
- **THEN** a interface mostra o andamento e, ao final, atualiza as visões com os itens novos

#### Scenario: Classroom não conectado
- **WHEN** a sincronização responde `CLASSROOM_NOT_CONNECTED`
- **THEN** a interface oferece "Conectar com Google"

### Requirement: Aplicativo instalável
O front-end MUST ser instalável como PWA, com manifesto (nome "Radar Acadêmico", ícones, cor de tema, `display: standalone`, `lang: pt-BR`) e service worker que mantém a casca da aplicação disponível sem rede.

#### Scenario: Instalação
- **WHEN** o usuário abre o site no Chrome do Android
- **THEN** o navegador oferece "Instalar app"

#### Scenario: Sem rede
- **WHEN** o app instalado é aberto sem conexão
- **THEN** a casca da aplicação abre e informa que está offline, em vez da página de erro do navegador

### Requirement: Receber compartilhamentos do celular
O PWA instalado MUST aparecer no menu de compartilhamento do sistema para texto, links, PDFs e imagens, e o conteúdo compartilhado MUST virar uma captura do usuário.

#### Scenario: Compartilhar mensagem do WhatsApp
- **WHEN** o usuário compartilha uma mensagem do WhatsApp com o Radar Acadêmico
- **THEN** o app abre com o painel de Nova Captura já preenchido com o texto, pronto para confirmar

#### Scenario: Compartilhar PDF
- **WHEN** o usuário compartilha um PDF
- **THEN** o app abre com o PDF anexado ao painel de Nova Captura

#### Scenario: Compartilhar sem sessão
- **WHEN** o usuário compartilha algo sem estar autenticado
- **THEN** ele é levado ao login e, depois de entrar, volta ao painel com o conteúdo compartilhado
