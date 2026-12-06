grammar Traffic;

policy   : ruleDecl+ EOF ;
ruleDecl : 'RULE' ID ':' 'IF' cond 'THEN' action ;

cond   : 'NOT' cond                                # NotCond
       | cond 'AND' cond                           # AndCond
       | cond 'OR' cond                            # OrCond
       | '(' cond ')'                              # ParenCond
       | expr CMP expr                             # CompareCond
       | expr 'IN_RANGE' '(' NUMBER ',' NUMBER ')' # RangeCond
       | ID '(' args? ')'                          # BoolCall
       ;
expr   : ID '(' args? ')'  # CallExpr
       | NUMBER            # NumberExpr
       | ID                # NameExpr
       ;
action : ID '(' args? ')' ;
args   : expr (',' expr)* ;

CMP     : '>' | '<' | '>=' | '<=' | '==' | '!=' ;
NUMBER  : '-'? [0-9]+ ('.' [0-9]+)? ;
ID      : [A-Za-z_] [A-Za-z_0-9]* ;
WS      : [ \t\r\n]+ -> skip ;
COMMENT : '#' ~[\r\n]* -> skip ;
